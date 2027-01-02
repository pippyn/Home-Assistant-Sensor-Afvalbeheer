import logging
from datetime import datetime, timedelta

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_RESOURCES, UnitOfMass
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.util import dt as dt_util

from homeassistant.components import persistent_notification

from .API import get_wastedata_from_config
from .const import (
    ATTR_DAYS_UNTIL,
    ATTR_HIDDEN,
    ATTR_DATA_STALE,
    ATTR_LAST_SUCCESSFUL_UPDATE,
    ATTR_LAST_UPDATE_SUCCESS,
    ATTR_SORT_DATE,
    ATTR_UPCOMING_DAY,
    ATTR_UPCOMING_WASTE_TYPES,
    ATTR_WASTE_COLLECTOR,
    CONF_ALWAYS_SHOW_DAY,
    CONF_BOLD_ICONS,
    CONF_BUILT_IN_ICONS,
    CONF_BUILT_IN_ICONS_NEW,
    CONF_DATE_FORMAT,
    CONF_DATE_OBJECT,
    CONF_DATE_ONLY,
    CONF_DAY_OF_WEEK,
    CONF_DAY_OF_WEEK_ONLY,
    CONF_DISABLE_ICONS,
    CONF_ENTRY_ID,
    CONF_ID,
    CONF_NAME,
    CONF_NAME_PREFIX,
    CONF_POSTCODE,
    CONF_STREET_NUMBER,
    CONF_UPCOMING,
    CONF_WASTE_COLLECTOR,
    DOMAIN,
    FRACTION_ICONS,
    FRACTION_ICONS_NEW,
    FRACTION_ICONS_NEW_BOLD,
    LANGUAGE_EN,
    NOTIFICATION_ID,
)
from .translation import async_prepare_translations, resolve_language, text, translate_date_text

_LOGGER = logging.getLogger(__name__)

# Which config entry uses a unique ID, for sensors that are still being added.
DATA_UNIQUE_ID_OWNERS = f"{DOMAIN}_unique_id_owners"

async def async_setup_platform(hass, config, async_add_entities, discovery_info=None):
    """
    Setup the waste management sensor platform.

    Args:
        hass: Home Assistant object.
        config: Configuration dictionary.
        async_add_entities: Callback to add entities to Home Assistant.
        discovery_info: Discovery information passed by Home Assistant.
    """
    _LOGGER.debug("Setup of sensor platform Afvalbeheer")

    if CONF_ENTRY_ID not in config:
        _LOGGER.info(
            "Legacy 'sensor: platform: afvalbeheer' YAML configuration detected for %s, "
            "importing to Config Flow", config.get(CONF_WASTE_COLLECTOR)
        )
        hass.async_create_task(
            hass.config_entries.flow.async_init(
                DOMAIN,
                context={"source": "import"},
                data=config,
            )
        )
        persistent_notification.async_create(
            hass,
            (
                f"Your YAML `sensor: platform: afvalbeheer` configuration for "
                f"**{config.get(CONF_WASTE_COLLECTOR)}** has been automatically imported to the new "
                f"Config Flow system.\n\n"
                f"**Next steps:**\n"
                f"1. Go to **Settings > Devices & Services > Afvalbeheer** to manage your configuration\n"
                f"2. Verify the imported settings are correct\n"
                f"3. **Remove the YAML configuration from your `configuration.yaml`** to avoid duplicate sensors\n"
                f"4. Restart Home Assistant after removing the YAML configuration"
            ),
            title="Afvalbeheer: YAML Import Complete",
            notification_id=f"{NOTIFICATION_ID}_yaml_import_{config.get(CONF_WASTE_COLLECTOR, '')}".lower(),
        )

    entry_id = config.get(CONF_ENTRY_ID)
    schedule_update = not entry_id and not (discovery_info and "config" in discovery_info)
    _LOGGER.debug("Schedule update: %s", schedule_update)

    config_data = discovery_info["config"] if discovery_info and "config" in discovery_info else config
    _LOGGER.debug(
        "Resolved config for waste collector: %s, resources: %s",
        config_data.get(CONF_WASTE_COLLECTOR),
        config_data.get(CONF_RESOURCES),
    )

    await async_prepare_translations(hass, resolve_language(config_data))

    if entry_id:
        data = hass.data[DOMAIN][entry_id]["waste_data"]
    else:
        data = hass.data[DOMAIN].get(config_data[CONF_ID], None) if not schedule_update else get_wastedata_from_config(hass, config)
    _LOGGER.debug("Data source: %s", data)

    entities = [WasteTypeSensor(data, resource, config_data) for resource in config_data[CONF_RESOURCES]]
    _LOGGER.debug("Created WasteTypeSensor entities: %s", entities)

    # Add diftar sensors for Omrin if credentials are provided
    if hasattr(data, 'collector') and hasattr(data.collector, 'diftar_data') and hasattr(data.collector, 'has_credentials') and data.collector.has_credentials:
        for waste_type in config_data[CONF_RESOURCES]:
            entities.append(OmrinDiftarSensor(data, waste_type, config_data))
            entities.append(OmrinWeightSensor(data, waste_type, config_data))
        _LOGGER.debug("Added OmrinDiftarSensor and OmrinWeightSensor entities for waste types: %s", config_data[CONF_RESOURCES])

    if config_data.get(CONF_UPCOMING):
        entities.extend([WasteDateSensor(data, config_data, timedelta(days=delta)) for delta in (0, 1)])
        entities.append(WasteUpcomingSensor(data, config_data))
        _LOGGER.debug("Added upcoming waste sensors.")

    if entry_id:
        for entity in entities:
            entity._attr_unique_id = _unique_id_for_entry(hass, entity.unique_id, entry_id)

    async_add_entities(entities, True)
    _LOGGER.debug("Entities added to Home Assistant.")

    if schedule_update:
        _LOGGER.debug("Scheduling data update.")
        await data.schedule_update(timedelta())


async def async_setup_entry(hass, entry: ConfigEntry, async_add_entities):
    """Set up Afvalbeheer sensors from a config entry."""
    config = dict(hass.data[DOMAIN][entry.entry_id]["config"])
    config[CONF_ENTRY_ID] = entry.entry_id  # Add entry_id to config


    await async_setup_platform(hass, config, async_add_entities)

class BaseSensor(RestoreEntity, SensorEntity):
    """
    Base class for waste management sensors.

    Attributes:
        data: Data source for waste information.
        config: Configuration dictionary for the sensor.
    """
    _attr_has_entity_name = True

    def __init__(self, data, config):
        self.data = data
        self.waste_collector = config.get(CONF_WASTE_COLLECTOR, "").lower()
        self.entry_id = config.get(CONF_ENTRY_ID)
        self.date_format = config.get(CONF_DATE_FORMAT)
        self.date_object = config.get(CONF_DATE_OBJECT)
        self.built_in_icons = config.get(CONF_BUILT_IN_ICONS)
        self.built_in_icons_new = config.get(CONF_BUILT_IN_ICONS_NEW)
        self.disable_icons = config.get(CONF_DISABLE_ICONS)
        self.bold_icons = config.get(CONF_BOLD_ICONS)
        self.language = resolve_language(config)
        self.day_of_week = config.get(CONF_DAY_OF_WEEK)
        self.day_of_week_only = config.get(CONF_DAY_OF_WEEK_ONLY)
        self.always_show_day = config.get(CONF_ALWAYS_SHOW_DAY)
        self.waste_types = config[CONF_RESOURCES]
        self.date_only = 1 if self.date_object else config.get(CONF_DATE_ONLY)
        self._today = text(self.language, "today")
        self._tomorrow = text(self.language, "tomorrow")
        self._hidden = False
        self._state = None
        self._attrs = {}
        self._entity_picture = None
        self._attr_unique_id = None
        self._config = config

    @property
    def state(self):
        """Return the state of the sensor."""
        return self._state

    @property
    def extra_state_attributes(self):
        """Return additional state attributes."""
        attributes = dict(self._attrs)
        collector = getattr(self.data, "collector", None)
        if collector is not None:
            attributes.update({
                ATTR_LAST_UPDATE_SUCCESS: collector.last_update_success,
                ATTR_LAST_SUCCESSFUL_UPDATE: collector.last_successful_update,
                ATTR_DATA_STALE: collector.last_update_success is not True,
            })
        return attributes

    @property
    def entity_picture(self):
        """Return the entity picture for the sensor."""
        return self._entity_picture

    @property
    def device_info(self):
        """Return device information for grouping entities."""
        return DeviceInfo(
            identifiers={(DOMAIN, self.entry_id)},
            name=f"Afvalbeheer {self.waste_collector.capitalize()}",
            manufacturer="Afvalbeheer",
            model=self.waste_collector.capitalize(),
            entry_type="service",
        )

    async def async_added_to_hass(self):
        """Restore the last known state when there is no calendar yet."""
        collector = getattr(self.data, "collector", None)
        if collector is not None and (collector.last_update_success or len(collector.collections)):
            # The sensor was already updated from the calendar. The last state may
            # belong to another day or address and could trigger automations.
            return
        state = await self.async_get_last_state()
        if state is not None:
            _LOGGER.debug("Restoring last state for sensor: %s", state)
            self._state = state.state
            self._restore_attributes(state)
            self._restore_entity_picture(state)

    def _restore_attributes(self, state):
        """Restore attributes from the previous state."""
        self._attrs = {
            key: value for key, value in {
                ATTR_WASTE_COLLECTOR: state.attributes.get(ATTR_WASTE_COLLECTOR),
                ATTR_HIDDEN: state.attributes.get(ATTR_HIDDEN),
                ATTR_SORT_DATE: state.attributes.get(ATTR_SORT_DATE),
                ATTR_DAYS_UNTIL: state.attributes.get(ATTR_DAYS_UNTIL),
                ATTR_UPCOMING_DAY: state.attributes.get(ATTR_UPCOMING_DAY),
                ATTR_UPCOMING_WASTE_TYPES: state.attributes.get(ATTR_UPCOMING_WASTE_TYPES),
            }.items() if value is not None
        }
        _LOGGER.debug("Restored attributes: %s", self._attrs)

    def _restore_entity_picture(self, state):
        """Restore the entity picture from the previous state."""
        if self.built_in_icons_new and not self.disable_icons:
            self._entity_picture = state.attributes.get("entity_picture")
            _LOGGER.debug("Restored entity picture: %s", self._entity_picture)

    def _classic_icon(self, icon):
        """Return the bold variant of a classic iconset icon when bold icons are enabled."""
        if icon and self.bold_icons:
            return icon + "-bold"
        return icon

    @property
    def _modern_icons(self):
        """Return the modern icon pictures, bold when bold icons are enabled."""
        return FRACTION_ICONS_NEW_BOLD if self.bold_icons else FRACTION_ICONS_NEW

    def _translate_state(self, state):
        translated = translate_date_text(self.language, state)
        _LOGGER.debug("Translated state: %s", translated)
        return translated

    def _no_collection_state(self):
        """Distinguish a confirmed absence from missing, stale calendar data."""
        collector = getattr(self.data, "collector", None)
        if collector is not None and collector.last_update_success is not True:
            return None
        return text(self.language, "none")

    def _format_date(self, collection_date):
        """
        Format a collection date with smart date display logic.
        """
        date_diff = (collection_date - datetime.now()).days + 1
        if self.date_object:
            return collection_date

        if self.date_only or (date_diff >= 8 and not self.always_show_day):
            formatted = collection_date.strftime(self.date_format)
        elif date_diff > 1:
            if self.day_of_week:
                if self.day_of_week_only:
                    formatted = collection_date.strftime("%A")
                else:
                    date_format = self.date_format
                    if "%A" not in date_format:
                        date_format = "%A, " + date_format
                    formatted = collection_date.strftime(date_format)
            else:
                formatted = collection_date.strftime(self.date_format)
        elif date_diff == 1:
            formatted = self._tomorrow if self.day_of_week_only else f"{self._tomorrow}, {collection_date.strftime(self.date_format)}"
        elif date_diff == 0:
            formatted = self._today if self.day_of_week_only else f"{self._today}, {collection_date.strftime(self.date_format)}"
        else:
            formatted = collection_date.strftime(self.date_format)

        if self.language != LANGUAGE_EN:
            formatted = self._translate_state(formatted)

        return formatted


class WasteTypeSensor(BaseSensor):
    """
    Sensor for specific waste types.

    Attributes:
        waste_type: The type of waste this sensor represents.
    """
    def __init__(self, data, waste_type, config):
        super().__init__(data, config)
        self.waste_type = waste_type
        self._name = _format_sensor(
            config.get(CONF_NAME), config.get(CONF_NAME_PREFIX), self.waste_collector, self.waste_type
        )
        self._attr_unique_id = _format_unique_id(
            config.get(CONF_NAME), config.get(CONF_NAME_PREFIX), self.waste_collector, self.waste_type, self.entry_id, config.get(CONF_POSTCODE), config.get(CONF_STREET_NUMBER)
        ).lower()
        self._days_until = None
        self._sort_date = 0
        self._set_picture(None)
        _LOGGER.debug("WasteTypeSensor initialized: %s", self._name)

    @property
    def icon(self):
        """Return the icon for the sensor."""
        if self.built_in_icons and not self.built_in_icons_new and not self.disable_icons:
            icon = self._classic_fraction_icon()
            return icon or super().icon
        return super().icon

    @property
    def name(self):
        """Return the name of the sensor."""
        return self._name

    @property
    def device_class(self):
        """Return the device class for timestamp sensors."""
        if self.date_object:
            return SensorDeviceClass.TIMESTAMP

    @property
    def state(self):
        """Return the state, as an ISO 8601 timestamp with a time zone for timestamp sensors.

        Home Assistant cannot use timestamps without a time zone in triggers and
        conditions. A state restored from an older version may not have one yet.
        """
        if not self.date_object or self._state is None:
            return self._state
        date = self._state if isinstance(self._state, datetime) else dt_util.parse_datetime(self._state)
        if date is None:
            return None
        if date.tzinfo is None:
            date = date.replace(tzinfo=dt_util.DEFAULT_TIME_ZONE)
        return date.isoformat()

    def _restore_entity_picture(self, state):
        """Restore the entity picture, preferring the current built-in icon."""
        if not self.disable_icons:
            if self.built_in_icons and not self.built_in_icons_new and self._classic_fraction_icon():
                self._entity_picture = None
            else:
                self._entity_picture = self._get_entity_picture(None) or state.attributes.get("entity_picture")
            _LOGGER.debug("Restored entity picture: %s", self._entity_picture)

    def update(self):
        """Update the state and attributes of the sensor."""
        _LOGGER.debug("Updating WasteTypeSensor: %s", self._name)
        collection = self.data.collections.get_first_upcoming_by_type(self.waste_type)
        if not collection:
            self._state = None
            self._hidden = True
            _LOGGER.debug("No upcoming collection found for waste type: %s", self.waste_type)
        else:
            self._hidden = False
            self._set_state(collection)
        self._set_picture(collection)
        self._set_attr(collection)
        _LOGGER.debug("Updated state for %s: %s", self._name, self._state)

    def _set_state(self, collection):
        """Set the state of the sensor based on collection data."""
        date_diff = (collection.date - datetime.now()).days + 1
        self._days_until = date_diff
        self._state = self._format_date(collection.date)
        _LOGGER.debug("State set for %s: %s", self._name, self._state)

    def _set_attr(self, collection):
        """Set the attributes of the sensor based on collection data."""
        self._attrs[ATTR_WASTE_COLLECTOR] = self.waste_collector
        self._attrs[ATTR_HIDDEN] = self._hidden
        if collection:
            self._attrs[ATTR_SORT_DATE] = int(collection.date.strftime("%Y%m%d"))
            self._attrs[ATTR_DAYS_UNTIL] = self._days_until
        else:
            self._attrs.pop(ATTR_SORT_DATE, None)
            self._attrs.pop(ATTR_DAYS_UNTIL, None)

        _LOGGER.debug("Attributes set for %s: %s", self._name, self._attrs)

    def _set_picture(self, collection):
        """Set the entity picture based on collection data."""
        if not self.disable_icons:
            self._entity_picture = self._get_entity_picture(collection)
            _LOGGER.debug("Entity picture set for %s: %s", self._name, self._entity_picture)
        else:
            self._entity_picture = None

    def _get_entity_picture(self, collection):
        """Get the appropriate entity picture for the waste type."""
        if self.disable_icons:
            return None
        if self.built_in_icons_new:
            key, waste_type_lower = _fraction_icon_keys(self.waste_type)
            icon = self._modern_icons.get(key) or self._modern_icons.get(waste_type_lower)
            if icon:
                return icon
            if collection and collection.icon_data:
                return collection.icon_data
            return None
        if self.built_in_icons and self._classic_fraction_icon():
            return None
        if collection and collection.icon_data:
            return collection.icon_data
        return None

    def _classic_fraction_icon(self):
        """Return the classic icon for this waste type, if one exists."""
        key, waste_type_lower = _fraction_icon_keys(self.waste_type)
        return self._classic_icon(FRACTION_ICONS.get(key) or FRACTION_ICONS.get(waste_type_lower))


class WasteDateSensor(BaseSensor):
    """
    Sensor for waste collections on specific dates.

    Attributes:
        date_delta: The number of days offset from today.
    """
    def __init__(self, data, config, date_delta):
        super().__init__(data, config)
        self.date_delta = date_delta
        if self.date_delta.days == 0:
            display_day = text(self.language, "today").capitalize()
            unique_day = "vandaag"
        else:
            display_day = text(self.language, "tomorrow").capitalize()
            unique_day = "morgen"

        self._name = _format_sensor(config.get(CONF_NAME), config.get(CONF_NAME_PREFIX), self.waste_collector, display_day)
        self._attr_unique_id = _format_unique_id(config.get(CONF_NAME), config.get(CONF_NAME_PREFIX), self.waste_collector, unique_day, self.entry_id, config.get(CONF_POSTCODE), config.get(CONF_STREET_NUMBER)).lower()
        self._set_picture()

    @property
    def name(self):
        """Return the name of the sensor."""
        return self._name

    @property
    def icon(self):
        """Return the icon for the sensor."""
        if self.built_in_icons and not self.built_in_icons_new and not self.disable_icons:
            if self.date_delta.days == 0:
                return self._classic_icon("afvalbeheer:today")
            elif self.date_delta.days == 1:
                return self._classic_icon("afvalbeheer:tomorrow")
        return super().icon

    def _set_picture(self):
        """Set the entity picture based on sensor type."""
        if self.built_in_icons_new and not self.disable_icons:
            key = "today" if self.date_delta.days == 0 else "tomorrow"
            self._entity_picture = self._modern_icons.get(key)
        else:
            self._entity_picture = None

    def update(self):
        """Update the state and attributes of the sensor."""
        date = datetime.now() + self.date_delta
        collections = self.data.collections.get_by_date(date, self.waste_types)
        if not collections:
            self._hidden = True
            self._state = self._no_collection_state()
        else:
            self._hidden = False
            self._state = ", ".join(sorted({x.waste_type for x in collections}))
        self._set_attr()
        self._set_picture()

    def _set_attr(self):
        """Set the attributes of the sensor."""
        self._attrs[ATTR_WASTE_COLLECTOR] = self.waste_collector
        self._attrs[ATTR_HIDDEN] = self._hidden


class WasteUpcomingSensor(BaseSensor):
    """
    Sensor for the first upcoming waste collection.

    Attributes:
        first_upcoming: Label for the first upcoming waste collection.
    """
    def __init__(self, data, config):
        super().__init__(data, config)
        self.first_upcoming = text(self.language, "first_upcoming").capitalize()
        self._name = _format_sensor(config.get(CONF_NAME), config.get(CONF_NAME_PREFIX), self.waste_collector, self.first_upcoming)
        self._attr_unique_id = _format_unique_id(config.get(CONF_NAME), config.get(CONF_NAME_PREFIX), self.waste_collector, "eerstvolgende", self.entry_id, config.get(CONF_POSTCODE), config.get(CONF_STREET_NUMBER)).lower()
        self.upcoming_day = None
        self.upcoming_waste_types = None
        self._set_picture()

    @property
    def name(self):
        """Return the name of the sensor."""
        return self._name

    @property
    def icon(self):
        """Return the icon for the sensor."""
        if self.built_in_icons and not self.built_in_icons_new and not self.disable_icons:
            return self._classic_icon("afvalbeheer:upcoming")
        return super().icon

    def _set_picture(self):
        """Set the entity picture based on sensor type."""
        if self.built_in_icons_new and not self.disable_icons:
            self._entity_picture = self._modern_icons.get("upcoming")
        else:
            self._entity_picture = None

    def update(self):
        """Update the state and attributes of the sensor."""
        collections = self.data.collections.get_first_upcoming(self.waste_types)
        if not collections:
            self._hidden = True
            self._state = self._no_collection_state()
            self.upcoming_day = None
            self.upcoming_waste_types = None
        else:
            self._hidden = False
            self.upcoming_day = self._format_date(collections[0].date)
            self.upcoming_waste_types = ", ".join(sorted([x.waste_type for x in collections]))
            self._state = f"{self.upcoming_day}: {self.upcoming_waste_types}"

        self._set_attr()
        self._set_picture()

    def _set_attr(self):
        """Set the attributes of the sensor."""
        self._attrs[ATTR_WASTE_COLLECTOR] = self.waste_collector
        self._attrs[ATTR_HIDDEN] = self._hidden
        self._attrs[ATTR_UPCOMING_DAY] = self.upcoming_day
        self._attrs[ATTR_UPCOMING_WASTE_TYPES] = self.upcoming_waste_types


def _format_sensor(name, name_prefix, waste_collector, sensor_type):
    """
    Format the sensor name based on its configuration.

    Args:
        name: The base name of the sensor.
        name_prefix: Kept for backwards compatibility.
        waste_collector: Name of the waste collector.
        sensor_type: Type of the sensor (e.g., waste type or date).

    Returns:
        Formatted sensor name as a string.
    """
    prefix = ""
    if name and name.strip().lower() != str(waste_collector).strip().lower():
        prefix = name.strip() + " "
    return prefix + sensor_type


def _fraction_icon_keys(waste_type):
    """
    Return the lookup keys for the fraction icons of a waste type.

    The 'Reiniging' prefix (used for bin cleaning by Cleanprofs and Frisse Kliko)
    is ignored, so the icon of the underlying fraction is used.
    """
    waste_type_lower = waste_type.lower().strip()
    if waste_type_lower.startswith("reiniging "):
        waste_type_lower = waste_type_lower[len("reiniging "):].strip()
    key = waste_type_lower.replace(" ", "-").replace("_", "-")
    return key, waste_type_lower


def _format_unique_id(name, name_prefix, waste_collector, sensor_type, entry_id, postcode=None, street_number=None):
    """
    Format a unique ID for the sensor that is consistent between YAML and Config Flow.

    Args:
        name: The base name of the sensor.
        name_prefix: Whether to include the waste collector's name as a prefix.
        waste_collector: Name of the waste collector.
        sensor_type: Type of the sensor (e.g., waste type or date).
        entry_id: Config entry ID (used for compatibility, but unique ID is based on config values).
        postcode: Postal code for uniqueness (optional).
        street_number: Street number for uniqueness (optional).

    Returns:
        Formatted unique ID as a string.
    """
    parts = [sensor_type]

    if str(waste_collector).lower() in ["cleanprofs", "frissekliko"] or name_prefix:
        parts.insert(0, str(waste_collector))
    if name and name.strip().lower() != str(waste_collector).strip().lower():
        parts.insert(1, name.strip())
    unique_id = "_".join(parts).replace(" ", "_").replace("-", "_").lower()
    return unique_id


def _unique_id_for_entry(hass, unique_id, entry_id):
    """
    Return a unique ID that no other config entry uses.

    Unique IDs do not contain the address, so a second address with the same
    collector would get the IDs of the first one. Existing IDs are kept, because
    changing them would lose the entity's history and customizations. Only an ID
    that belongs to another entry is extended with the entry ID.
    """
    registry = er.async_get(hass)
    extended_id = f"{unique_id}_{entry_id}".lower()
    if registry.async_get_entity_id("sensor", DOMAIN, extended_id):
        return extended_id

    owners = hass.data.setdefault(DATA_UNIQUE_ID_OWNERS, {})
    entity_id = registry.async_get_entity_id("sensor", DOMAIN, unique_id)
    owner = registry.async_get(entity_id).config_entry_id if entity_id else owners.get(unique_id)
    if owner and owner != entry_id and hass.config_entries.async_get_entry(owner):
        return extended_id

    owners[unique_id] = entry_id
    return unique_id


class OmrinDiftarSensor(BaseSensor):
    """
    Sensor showing diftar (emptying history) data for an Omrin waste type.

    State: number of times emptied this year.
    Attributes: last emptied date, all emptied dates this year, total weight.
    """
    def __init__(self, data, waste_type, config):
        super().__init__(data, config)
        self.waste_type = waste_type
        self._name = _format_sensor(
            config.get(CONF_NAME), config.get(CONF_NAME_PREFIX), self.waste_collector, f"{self.waste_type} aantal ophalingen dit jaar"
        )
        self._attr_unique_id = _format_unique_id(
            config.get(CONF_NAME), config.get(CONF_NAME_PREFIX), self.waste_collector, f"{self.waste_type}_aantal_ophalingen_dit_jaar", self.entry_id, config.get(CONF_POSTCODE), config.get(CONF_STREET_NUMBER)
        ).lower()

    @property
    def name(self):
        """Return the name of the sensor."""
        return self._name

    @property
    def icon(self):
        """Return the icon for the sensor."""
        return "mdi:delete-clock"

    def update(self):
        """Update the state and attributes of the diftar sensor."""
        diftar_data = getattr(self.data.collector, 'diftar_data', {})
        waste_info = diftar_data.get(self.waste_type, None)

        if not waste_info:
            # Omrin only sends diftar data for the bins that are charged per emptying.
            # No data is not the same as no emptyings, so the state stays unknown.
            self._state = None
            self._attrs = {
                ATTR_WASTE_COLLECTOR: self.waste_collector,
                'last_emptied': None,
                'emptied_dates_this_year': [],
                'total_count_this_year': None,
                'total_weight': None,
            }
            return

        self._state = waste_info['current_year_count']

        last_emptied = waste_info.get('last_emptied')
        current_year_dates = waste_info.get('current_year_dates', [])

        self._attrs = {
            ATTR_WASTE_COLLECTOR: self.waste_collector,
            'last_emptied': last_emptied.strftime('%Y-%m-%d') if last_emptied else None,
            'emptied_dates_this_year': [d.strftime('%Y-%m-%d') for d in current_year_dates],
            'total_count_this_year': waste_info.get('current_year_count', 0),
            'total_weight': waste_info.get('total_weight', 0),
        }

        # Add per-year pickup counts as attributes (e.g. ophalingen_2024: 5)
        per_year_counts = waste_info.get('per_year_counts', {})
        for year, count in sorted(per_year_counts.items()):
            self._attrs[f'ophalingen_{year}'] = count


class OmrinWeightSensor(BaseSensor):
    """
    Sensor showing the collected weight for an Omrin waste type.

    State: weight collected this year in kg, unknown when the bin is not weighed.
    Attributes: weight of the last emptying, of each emptying this year and per year.
    """
    _attr_device_class = SensorDeviceClass.WEIGHT
    _attr_state_class = SensorStateClass.TOTAL
    _attr_native_unit_of_measurement = UnitOfMass.KILOGRAMS
    _attr_suggested_display_precision = 1
    _attr_icon = "mdi:weight-kilogram"

    def __init__(self, data, waste_type, config):
        super().__init__(data, config)
        self.waste_type = waste_type
        self._attr_name = _format_sensor(
            config.get(CONF_NAME), config.get(CONF_NAME_PREFIX), self.waste_collector, f"{self.waste_type} gewicht dit jaar"
        )
        self._attr_unique_id = _format_unique_id(
            config.get(CONF_NAME), config.get(CONF_NAME_PREFIX), self.waste_collector, f"{self.waste_type}_gewicht_dit_jaar", self.entry_id, config.get(CONF_POSTCODE), config.get(CONF_STREET_NUMBER)
        ).lower()

    @property
    def state(self):
        """Return the state through SensorEntity, so another unit can be chosen."""
        return SensorEntity.state.fget(self)

    async def async_added_to_hass(self):
        """Stay unknown until there is data, an old weight may belong to another year."""

    def update(self):
        """Update the state and attributes of the weight sensor."""
        diftar_data = getattr(self.data.collector, 'diftar_data', {})
        waste_info = diftar_data.get(self.waste_type) or {}

        self._attr_native_value = waste_info.get('current_year_weight')
        # The weight starts again at 0 each year
        year = waste_info.get('current_year')
        if year != dt_util.now().year:
            # Do not publish last year's cached annual total after midnight or a failed refresh.
            self._attr_native_value = None
        self._attr_last_reset = dt_util.start_of_local_day(datetime(year, 1, 1)) if year else None

        last_emptied = waste_info.get('last_emptied')
        self._attrs = {
            ATTR_WASTE_COLLECTOR: self.waste_collector,
            'last_emptied': last_emptied.strftime('%Y-%m-%d') if last_emptied else None,
            'last_weight': waste_info.get('last_weight'),
            'weights_this_year': [
                {'date': date.strftime('%Y-%m-%d'), 'weight': weight}
                for date, weight in waste_info.get('current_year_weighings', [])
            ],
        }

        # Add the weight per year as attributes (e.g. gewicht_2024: 120.5)
        for year, weight in sorted(waste_info.get('per_year_weights', {}).items()):
            self._attrs[f'gewicht_{year}'] = weight
