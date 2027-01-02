import logging
import voluptuous as vol
import uuid
import json
import requests
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.const import CONF_NAME
from homeassistant.helpers import selector
from .const import (
    DOMAIN, CONF_ID, CONF_WASTE_COLLECTOR, CONF_POSTCODE, CONF_STREET_NUMBER, CONF_SUFFIX,
    CONF_RESOURCES, CONF_NAME_PREFIX, CONF_DATE_FORMAT, CONF_UPCOMING, CONF_DATE_ONLY,
    CONF_DATE_OBJECT, CONF_BUILT_IN_ICONS, CONF_BUILT_IN_ICONS_NEW, CONF_DISABLE_ICONS,
    CONF_ICON_SET, CONF_BOLD_ICONS, ICON_SET_DEFAULT, ICON_SET_CLASSIC, ICON_SET_MODERN,
    ICON_SET_CLASSIC_BOLD, ICON_SET_MODERN_BOLD,
    CONF_TRANSLATE_DAYS, CONF_LANGUAGE, LANGUAGE_NL, LANGUAGE_EN, LANGUAGE_FR, LANGUAGE_EL, LANGUAGE_DE,
    CONF_DAY_OF_WEEK, CONF_DAY_OF_WEEK_ONLY, CONF_ALWAYS_SHOW_DAY,
    CONF_STREET_NAME, CONF_CITY_NAME, CONF_ADDRESS_ID, CONF_CUSTOMER_ID, CONF_UPDATE_INTERVAL,
    CONF_CUSTOM_MAPPING, DEFAULT_CONFIG, XIMMIO_COLLECTOR_IDS, CONF_EMAIL, CONF_PASSWORD
)

_LOGGER = logging.getLogger(__name__)

WASTE_COLLECTORS = [
    "ACV", "Afval3xBeter", "Afvalstoffendienstkalender", "AfvalAlert",
    "Almere", "AlphenAanDenRijn", "Amsterdam", "AreaReiniging", "Assen", "Avalex", "Avri", "BAR",
    "Berkelland", "Best", "Blink", "Breda", "Circulus", "Cleanprofs", "Cranendonck",
    "Cyclus", "DAR", "DeAfvalApp", "DeFryskeMarren", "Demo", "DenHaag", "Drimmelen", "FrisseKliko", "GAD",
    "Groningen", "Hellendoorn", "HVC", "Irado", "Leiden", "Limburg.NET", "Lingewaard", "Maassluis", "Meerlanden",
    "Middelburg", "Middelburg-Vlissingen", "MijnAfvalwijzer", "Mijnafvalzaken", "Montferland",
    "Montfoort", "Nijkerk", "Offalkalinder", "Omrin", "Oostzaan", "OudeIJsselstreek", "PeelEnMaas", "PreZero",
    "Purmerend", "RAD", "RecycleApp", "RD4", "RWM", "Reinis", "ROVA", "RMN", "Saver",
    "Schouwen-Duiveland", "Sliedrecht", "Spaarnelanden", "SudwestFryslan", "Tilburg",
    "TwenteMilieu", "Uithoorn", "Utrecht", "Venlo","Venray", "Voorschoten", "Waalre", "Waardlanden", "Westland",
    "Woerden", "ZRD"
]

LANGUAGE_OPTIONS = [
    {"value": LANGUAGE_NL, "label": "Nederlands"},
    {"value": LANGUAGE_EN, "label": "English"},
    {"value": LANGUAGE_FR, "label": "Français"},
    {"value": LANGUAGE_EL, "label": "Ελληνικά"},
    {"value": LANGUAGE_DE, "label": "Deutsch"},
]


def _default_language(config):
    language = config.get(CONF_LANGUAGE)
    if language:
        return language

    return LANGUAGE_NL if config.get(CONF_TRANSLATE_DAYS, DEFAULT_CONFIG[CONF_TRANSLATE_DAYS]) else LANGUAGE_EN


def _icon_set_from_config(config):
    """
    Return the icon set selection for the stored icon options.

    Args:
        config: Config entry data and options.

    Returns:
        One of the ICON_SET_* values.
    """
    bold = config.get(CONF_BOLD_ICONS)
    if config.get(CONF_DISABLE_ICONS):
        return ICON_SET_DEFAULT
    if config.get(CONF_BUILT_IN_ICONS_NEW):
        return ICON_SET_MODERN_BOLD if bold else ICON_SET_MODERN
    if config.get(CONF_BUILT_IN_ICONS):
        return ICON_SET_CLASSIC_BOLD if bold else ICON_SET_CLASSIC
    return ICON_SET_DEFAULT


def _apply_icon_set(data):
    """Replace the icon set selection with the icon options used by the sensors."""
    icon_set = data.pop(CONF_ICON_SET, None)
    if icon_set is None:
        return
    data[CONF_BUILT_IN_ICONS] = icon_set in (ICON_SET_CLASSIC, ICON_SET_CLASSIC_BOLD)
    data[CONF_BUILT_IN_ICONS_NEW] = icon_set in (ICON_SET_MODERN, ICON_SET_MODERN_BOLD)
    data[CONF_BOLD_ICONS] = icon_set in (ICON_SET_CLASSIC_BOLD, ICON_SET_MODERN_BOLD)
    data[CONF_DISABLE_ICONS] = False


def _icon_set_selector():
    return selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=[ICON_SET_DEFAULT, ICON_SET_CLASSIC, ICON_SET_CLASSIC_BOLD, ICON_SET_MODERN, ICON_SET_MODERN_BOLD],
            mode=selector.SelectSelectorMode.DROPDOWN,
            translation_key=CONF_ICON_SET,
        )
    )


def _optional_text(key, current):
    """
    Return the schema key for a text field that the user may leave empty.

    The frontend leaves empty fields out of the submitted data. With a default,
    the old value would then be filled in again, so it is only suggested.
    """
    return vol.Optional(key, description={"suggested_value": current})


def _build_resources_schema(available_resources, defaults, is_ximmio_collector, include_name_fields):
    """
    Build the data schema for the "resources" step, shared between the setup
    flow (AfvalbeheerConfigFlow) and the options flow (AfvalbeheerOptionsFlowHandler).

    Args:
        available_resources: Waste types offered by the collector, used as select options.
        defaults: Resolved default value for every field the schema may contain.
        is_ximmio_collector: Whether to include the Ximmio-specific address/customer fields.
        include_name_fields: Whether to include CONF_NAME/CONF_NAME_PREFIX (setup flow only;
            these cannot be changed once the entry exists).

    Returns:
        A dict suitable for vol.Schema().
    """
    schema_dict = {
        vol.Required(CONF_RESOURCES, default=defaults[CONF_RESOURCES]): selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=available_resources,
                multiple=True,
                mode=selector.SelectSelectorMode.DROPDOWN,
            )
        ),
    }
    if include_name_fields:
        schema_dict[vol.Optional(CONF_NAME, default=defaults[CONF_NAME])] = selector.TextSelector(
            selector.TextSelectorConfig(type=selector.TextSelectorType.TEXT)
        )
        schema_dict[vol.Optional(CONF_NAME_PREFIX, default=defaults[CONF_NAME_PREFIX])] = selector.BooleanSelector()

    # Date and time settings
    schema_dict.update({
        vol.Optional(CONF_DATE_FORMAT, default=defaults[CONF_DATE_FORMAT]): selector.TextSelector(),
        vol.Optional(CONF_UPCOMING, default=defaults[CONF_UPCOMING]): selector.BooleanSelector(),
        vol.Optional(CONF_DATE_ONLY, default=defaults[CONF_DATE_ONLY]): selector.BooleanSelector(),
        vol.Optional(CONF_DATE_OBJECT, default=defaults[CONF_DATE_OBJECT]): selector.BooleanSelector(),
        vol.Optional(CONF_LANGUAGE, default=defaults[CONF_LANGUAGE]): selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=LANGUAGE_OPTIONS,
                mode=selector.SelectSelectorMode.DROPDOWN,
            )
        ),
        vol.Optional(CONF_DAY_OF_WEEK, default=defaults[CONF_DAY_OF_WEEK]): selector.BooleanSelector(),
        vol.Optional(CONF_DAY_OF_WEEK_ONLY, default=defaults[CONF_DAY_OF_WEEK_ONLY]): selector.BooleanSelector(),
        vol.Optional(CONF_ALWAYS_SHOW_DAY, default=defaults[CONF_ALWAYS_SHOW_DAY]): selector.BooleanSelector(),
    })

    # Icon settings
    schema_dict.update({
        vol.Optional(CONF_ICON_SET, default=defaults[CONF_ICON_SET]): _icon_set_selector(),
    })

    # Advanced settings
    schema_dict.update({
        vol.Optional(CONF_UPDATE_INTERVAL, default=defaults[CONF_UPDATE_INTERVAL]): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=0,
                max=168,  # Max 1 week in hours
                step=1,
                mode=selector.NumberSelectorMode.BOX,
                unit_of_measurement="hours"
            )
        ),
    })

    # Add Ximmio-specific fields conditionally
    if is_ximmio_collector:
        schema_dict.update({
            _optional_text(CONF_ADDRESS_ID, defaults[CONF_ADDRESS_ID]): selector.TextSelector(),
            _optional_text(CONF_CUSTOMER_ID, defaults[CONF_CUSTOMER_ID]): selector.TextSelector(),
        })

    return schema_dict


# Maps the error keys returned by _async_get_available_resources to the
# translation keys shown on the "resources" form. Shared between both flows.
RESOURCES_ERROR_MAP = {
    "import_failed": "import_error",
    "no_data": "connection_error",
    "invalid_data": "invalid_collector",
    "no_resources": "no_resources",
    "api_error": "connection_error",
}


def _ximmio_ids(values):
    """Return the Ximmio address and customer ID, empty when they are not set."""
    return {key: values.get(key) or "" for key in (CONF_ADDRESS_ID, CONF_CUSTOMER_ID)}


def _keep_user_input(defaults, user_input):
    """Show the submitted values again, except the waste types, which may have changed."""
    submitted = {**user_input, **_ximmio_ids(user_input)}
    defaults.update({
        key: value for key, value in submitted.items() if key in defaults and key != CONF_RESOURCES
    })


async def _async_get_available_resources(hass, address, custom_mapping=None):
    """
    Fetch the available waste types for an address from the selected collector.

    Shared between AfvalbeheerConfigFlow and AfvalbeheerOptionsFlowHandler so both
    flows use the exact same lookup/error-mapping logic.
    """
    try:
        from .API import get_wastedata_from_config
    except ImportError as e:
        _LOGGER.error("Failed to import API module: %s", e)
        return {"error": "import_failed", "resources": []}

    config = {
        CONF_WASTE_COLLECTOR: address[CONF_WASTE_COLLECTOR],
        CONF_POSTCODE: address[CONF_POSTCODE],
        CONF_STREET_NUMBER: address[CONF_STREET_NUMBER],
        CONF_SUFFIX: address.get(CONF_SUFFIX, ""),
        CONF_RESOURCES: ["restafval"],
        CONF_CUSTOM_MAPPING: custom_mapping or {},
    }
    collector_lower = address[CONF_WASTE_COLLECTOR].lower()
    if collector_lower == "limburg.net":
        config[CONF_CITY_NAME] = address.get(CONF_CITY_NAME, "")
    if collector_lower in ["limburg.net", "recycleapp"]:
        config[CONF_STREET_NAME] = address.get(CONF_STREET_NAME, "")
    if collector_lower in XIMMIO_COLLECTOR_IDS:
        config.update(_ximmio_ids(address))

    try:
        data = await hass.async_add_executor_job(get_wastedata_from_config, hass, config)
        if not data:
            _LOGGER.warning("No data returned from waste collector API for %s", address[CONF_WASTE_COLLECTOR])
            return {"error": "no_data", "resources": []}
        if not hasattr(data, "collections"):
            _LOGGER.warning("Data object missing collections attribute for %s", address[CONF_WASTE_COLLECTOR])
            return {"error": "invalid_data", "resources": []}

        await data.collector.update()
        resources = data.collections.get_available_waste_types()
        if not resources:
            _LOGGER.warning("No waste types found for %s at %s %s",
                          address[CONF_WASTE_COLLECTOR], address[CONF_POSTCODE], address[CONF_STREET_NUMBER])
            return {"error": "no_resources", "resources": []}

        # Apply custom mapping to resources if provided
        if custom_mapping:
            mapped_resources = []
            for resource in resources:
                # If there's a mapping for this resource, use the mapped name
                mapped_name = custom_mapping.get(resource, resource)
                mapped_resources.append(mapped_name)
            resources = mapped_resources

        _LOGGER.debug("Found %d waste types for %s: %s", len(resources), address[CONF_WASTE_COLLECTOR], resources)
        return {"error": None, "resources": resources}

    except (requests.exceptions.RequestException, KeyError, ValueError, TypeError, AttributeError) as e:
        _LOGGER.error("Error fetching waste types for %s: %s", address[CONF_WASTE_COLLECTOR], e)
        return {"error": "api_error", "resources": []}


class AfvalbeheerConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    
    VERSION = 3  # Increment this when config structure changes  
    MINOR_VERSION = 2
    
    def __init__(self):
        super().__init__()
        self._custom_mapping = {}
        self._omrin_credentials = {}
        self._shown_resources = []
    

    async def async_step_import(self, import_config):
        """Import a config entry from YAML configuration."""
        _LOGGER.warning("=== YAML IMPORT STARTED ===")
        _LOGGER.warning("Importing YAML configuration for %s", import_config.get(CONF_WASTE_COLLECTOR))
        
        # Check existing config entries
        existing_entries = self._async_current_entries()
        _LOGGER.warning("Found %d existing config entries", len(existing_entries))
        for entry in existing_entries:
            _LOGGER.warning("Existing entry: %s (version %s.%s)", 
                          entry.title, entry.version, entry.minor_version)
        
        # Create a unique entry title
        title = f"{import_config.get(CONF_WASTE_COLLECTOR)} (Imported from YAML)"
        
        # Check if this config already exists
        for entry in self._async_current_entries():
            existing_config = {**entry.data, **entry.options}
            if (existing_config.get(CONF_WASTE_COLLECTOR) == import_config.get(CONF_WASTE_COLLECTOR) and
                existing_config.get(CONF_POSTCODE) == import_config.get(CONF_POSTCODE) and
                existing_config.get(CONF_STREET_NUMBER) == import_config.get(CONF_STREET_NUMBER)):
                _LOGGER.info("Configuration already exists for %s at %s %s, skipping import", 
                           import_config.get(CONF_WASTE_COLLECTOR),
                           import_config.get(CONF_POSTCODE),
                           import_config.get(CONF_STREET_NUMBER))
                return self.async_abort(reason="already_configured")
        
        # Convert YAML config to config flow format
        config_data = {}
        
        # Required fields
        config_data[CONF_WASTE_COLLECTOR] = import_config[CONF_WASTE_COLLECTOR]
        config_data[CONF_POSTCODE] = import_config[CONF_POSTCODE]
        config_data[CONF_STREET_NUMBER] = str(import_config[CONF_STREET_NUMBER])
        
        # Handle case-insensitive resource matching
        yaml_resources = import_config[CONF_RESOURCES]
        try:
            # Try to get available resources to match against
            temp_config = {
                CONF_WASTE_COLLECTOR: import_config[CONF_WASTE_COLLECTOR],
                CONF_POSTCODE: import_config[CONF_POSTCODE],
                CONF_STREET_NUMBER: str(import_config[CONF_STREET_NUMBER]),
                CONF_SUFFIX: import_config.get(CONF_SUFFIX, ""),
                CONF_CITY_NAME: import_config.get(CONF_CITY_NAME, ""),
                CONF_STREET_NAME: import_config.get(CONF_STREET_NAME, ""),
                CONF_RESOURCES: ["restafval"],  # Dummy resource for API call
            }
            
            from .API import get_wastedata_from_config
            data = get_wastedata_from_config(self.hass, temp_config)
            if data and hasattr(data, 'collections'):
                # Fetch collector data once (no scheduling) before reading resources
                await data.collector.update()
                # Get available resources from API
                available_resources = data.collections.get_available_waste_types()
                if available_resources:
                    # Create case-insensitive mapping
                    resource_mapping = {res.lower(): res for res in available_resources}
                    
                    # Map YAML resources to correct case
                    matched_resources = []
                    for yaml_res in yaml_resources:
                        yaml_res_lower = yaml_res.lower()
                        if yaml_res_lower in resource_mapping:
                            matched_resources.append(resource_mapping[yaml_res_lower])
                        else:
                            # Keep original if no match found
                            matched_resources.append(yaml_res)
                    
                    config_data[CONF_RESOURCES] = matched_resources
                    _LOGGER.info("Mapped YAML resources %s to API resources %s", yaml_resources, matched_resources)
                else:
                    config_data[CONF_RESOURCES] = yaml_resources
            else:
                config_data[CONF_RESOURCES] = yaml_resources
        except (requests.exceptions.RequestException, KeyError, ValueError, TypeError, AttributeError) as e:
            _LOGGER.warning("Could not fetch resources for case matching during import: %s", e)
            config_data[CONF_RESOURCES] = yaml_resources
        
        # Optional fields with defaults
        config_data[CONF_SUFFIX] = import_config.get(CONF_SUFFIX, DEFAULT_CONFIG[CONF_SUFFIX])
        config_data[CONF_CITY_NAME] = import_config.get(CONF_CITY_NAME, "")
        config_data[CONF_STREET_NAME] = import_config.get(CONF_STREET_NAME, "")
        config_data[CONF_NAME] = import_config.get(CONF_NAME, DEFAULT_CONFIG[CONF_NAME])
        config_data[CONF_NAME_PREFIX] = import_config.get(CONF_NAME_PREFIX, DEFAULT_CONFIG[CONF_NAME_PREFIX])
        config_data[CONF_DATE_FORMAT] = import_config.get(CONF_DATE_FORMAT, DEFAULT_CONFIG[CONF_DATE_FORMAT])
        config_data[CONF_UPCOMING] = import_config.get(CONF_UPCOMING, DEFAULT_CONFIG[CONF_UPCOMING])
        config_data[CONF_DATE_ONLY] = import_config.get(CONF_DATE_ONLY, DEFAULT_CONFIG[CONF_DATE_ONLY])
        config_data[CONF_DATE_OBJECT] = import_config.get(CONF_DATE_OBJECT, DEFAULT_CONFIG[CONF_DATE_OBJECT])
        config_data[CONF_BUILT_IN_ICONS] = import_config.get(CONF_BUILT_IN_ICONS, DEFAULT_CONFIG[CONF_BUILT_IN_ICONS])
        config_data[CONF_BUILT_IN_ICONS_NEW] = import_config.get(CONF_BUILT_IN_ICONS_NEW, DEFAULT_CONFIG[CONF_BUILT_IN_ICONS_NEW])
        config_data[CONF_DISABLE_ICONS] = import_config.get(CONF_DISABLE_ICONS, DEFAULT_CONFIG[CONF_DISABLE_ICONS])
        config_data[CONF_BOLD_ICONS] = import_config.get(CONF_BOLD_ICONS, DEFAULT_CONFIG[CONF_BOLD_ICONS])
        config_data[CONF_TRANSLATE_DAYS] = import_config.get(CONF_TRANSLATE_DAYS, DEFAULT_CONFIG[CONF_TRANSLATE_DAYS])
        config_data[CONF_LANGUAGE] = import_config.get(CONF_LANGUAGE, _default_language(config_data))
        config_data[CONF_DAY_OF_WEEK] = import_config.get(CONF_DAY_OF_WEEK, DEFAULT_CONFIG[CONF_DAY_OF_WEEK])
        config_data[CONF_DAY_OF_WEEK_ONLY] = import_config.get(CONF_DAY_OF_WEEK_ONLY, DEFAULT_CONFIG[CONF_DAY_OF_WEEK_ONLY])
        config_data[CONF_ALWAYS_SHOW_DAY] = import_config.get(CONF_ALWAYS_SHOW_DAY, DEFAULT_CONFIG[CONF_ALWAYS_SHOW_DAY])
        
        # Advanced options
        config_data[CONF_ADDRESS_ID] = import_config.get(CONF_ADDRESS_ID, DEFAULT_CONFIG[CONF_ADDRESS_ID])
        config_data[CONF_CUSTOMER_ID] = import_config.get(CONF_CUSTOMER_ID, DEFAULT_CONFIG[CONF_CUSTOMER_ID])
        config_data[CONF_UPDATE_INTERVAL] = import_config.get(CONF_UPDATE_INTERVAL, DEFAULT_CONFIG[CONF_UPDATE_INTERVAL])
        config_data[CONF_CUSTOM_MAPPING] = import_config.get(CONF_CUSTOM_MAPPING, DEFAULT_CONFIG[CONF_CUSTOM_MAPPING])
        
        # Generate unique ID for this configuration entry
        config_data[CONF_ID] = str(uuid.uuid4())
        
        # Clean up old YAML entities before creating new config entry
        await self._cleanup_yaml_entities(import_config)
        
        _LOGGER.warning("Creating config entry with data: postcode=%s, street_number=%s", 
                       config_data.get(CONF_POSTCODE), config_data.get(CONF_STREET_NUMBER))
        
        return self.async_create_entry(title=title, data=config_data)
    
    async def _cleanup_yaml_entities(self, import_config):
        """Remove old YAML entities that don't have a config_entry_id."""
        from homeassistant.helpers import entity_registry as er
        
        entity_registry = er.async_get(self.hass)
        waste_collector = import_config.get(CONF_WASTE_COLLECTOR, "").lower()
        resources = import_config.get(CONF_RESOURCES, [])
        
        _LOGGER.info("Cleaning up old YAML entities for waste collector: %s", waste_collector)
        
        entities_to_remove = []
        
        # Find entities that likely belong to this YAML config but have no config_entry_id
        for entity in entity_registry.entities.values():
            if (entity.domain == "sensor" and 
                entity.platform == DOMAIN and 
                entity.config_entry_id is None):  # Pure YAML entities have no config_entry_id
                
                entity_name = entity.entity_id.replace("sensor.", "")
                
                # Check if entity matches this waste collector's resources
                matches_collector = waste_collector in entity_name.lower()
                matches_resource = any(resource.lower() in entity_name.lower() for resource in resources)
                matches_upcoming = any(keyword in entity_name.lower() for keyword in 
                                     ["today", "tomorrow", "vandaag", "morgen", "eerstvolgende", "first", "upcoming"])
                
                if matches_collector or matches_resource or matches_upcoming:
                    entities_to_remove.append(entity.entity_id)
                    _LOGGER.info("Found YAML entity to remove: %s (unique_id: %s)", 
                               entity.entity_id, entity.unique_id)
        
        # Remove the old YAML entities
        removed_count = 0
        for entity_id in entities_to_remove:
            try:
                _LOGGER.info("Removing YAML entity: %s", entity_id)
                entity_registry.async_remove(entity_id)
                removed_count += 1
            except KeyError as e:
                _LOGGER.error("Failed to remove YAML entity %s: %s", entity_id, e)
        
        _LOGGER.info("YAML cleanup completed. Removed %d entities", removed_count)

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            self._collector = user_input[CONF_WASTE_COLLECTOR]
            return await self.async_step_address()
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({
                vol.Required(CONF_WASTE_COLLECTOR, default=""): vol.In(WASTE_COLLECTORS),
            }),
            errors=errors,
        )

    async def async_step_address(self, user_input=None):
        errors = {}
        collector = getattr(self, "_collector", "")
        collector_lower = collector.lower()
        show_city = collector_lower == "limburg.net"
        show_street = collector_lower in ["limburg.net", "recycleapp"]

        schema_dict = {
            vol.Required(CONF_POSTCODE): str,
            vol.Required(CONF_STREET_NUMBER): str,
            vol.Optional(CONF_SUFFIX, default=DEFAULT_CONFIG[CONF_SUFFIX]): str,
        }
        if show_city:
            schema_dict[vol.Required(CONF_CITY_NAME)] = str
        if show_street:
            schema_dict[vol.Required(CONF_STREET_NAME)] = str

        if user_input is not None:
            self._address_input = {CONF_WASTE_COLLECTOR: self._collector, **user_input}
            if self._collector == "Omrin":
                return await self.async_step_omrin_credentials()
            return await self.async_step_mapping()
        return self.async_show_form(
            step_id="address",
            data_schema=vol.Schema(schema_dict),
            errors=errors,
        )

    async def async_step_omrin_credentials(self, user_input=None):
        """Optional credentials step for Omrin users (enables diftar data)."""
        errors = {}
        if user_input is not None:
            self._omrin_credentials = user_input
            return await self.async_step_mapping()

        schema_dict = {
            vol.Optional(CONF_EMAIL, default=""): selector.TextSelector(
                selector.TextSelectorConfig(type=selector.TextSelectorType.EMAIL)
            ),
            vol.Optional(CONF_PASSWORD, default=""): selector.TextSelector(
                selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
            ),
        }

        return self.async_show_form(
            step_id="omrin_credentials",
            data_schema=vol.Schema(schema_dict),
            errors=errors,
        )

    async def async_step_mapping(self, user_input=None):
        """Handle the custom mapping step."""
        errors = {}
        
        if user_input is not None:
            # Check if user wants to use custom mapping
            use_custom_mapping = user_input.get("use_custom_mapping", False)
            
            if use_custom_mapping and CONF_CUSTOM_MAPPING in user_input:
                # Validate and parse custom mapping JSON
                try:
                    mapping_str = user_input[CONF_CUSTOM_MAPPING].strip()
                    if mapping_str == "":
                        self._custom_mapping = {}
                    else:
                        self._custom_mapping = json.loads(mapping_str)
                except json.JSONDecodeError:
                    errors["base"] = "invalid_custom_mapping"
                    
                    # Re-show form with error
                    schema_dict = {
                        vol.Required("use_custom_mapping", default=True): selector.BooleanSelector(),
                        vol.Optional(CONF_CUSTOM_MAPPING, default=mapping_str): selector.TextSelector(
                            selector.TextSelectorConfig(
                                multiline=True,
                                type=selector.TextSelectorType.TEXT
                            )
                        ),
                    }
                    
                    return self.async_show_form(
                        step_id="mapping",
                        data_schema=vol.Schema(schema_dict),
                        errors=errors,
                    )
            elif use_custom_mapping and CONF_CUSTOM_MAPPING not in user_input:
                # User wants custom mapping but form doesn't have the field yet
                # Show the form with the custom mapping field
                schema_dict = {
                    vol.Required("use_custom_mapping", default=True): selector.BooleanSelector(),
                    vol.Optional(CONF_CUSTOM_MAPPING, default="{}"): selector.TextSelector(
                        selector.TextSelectorConfig(
                            multiline=True,
                            type=selector.TextSelectorType.TEXT
                        )
                    ),
                }
                
                return self.async_show_form(
                    step_id="mapping",
                    data_schema=vol.Schema(schema_dict),
                    errors=errors,
                )
            else:
                # No custom mapping
                self._custom_mapping = {}
            
            # Proceed to resource selection
            return await self.async_step_resources()
        
        # Show the initial custom mapping form
        schema_dict = {
            vol.Required("use_custom_mapping", default=False): selector.BooleanSelector(),
        }
        
        return self.async_show_form(
            step_id="mapping",
            data_schema=vol.Schema(schema_dict),
            errors=errors,
        )

    async def async_step_resources(self, user_input=None):
        errors = {}
        # The form itself holds the Ximmio IDs, so they are only known once it is submitted.
        address = {**self._address_input, **_ximmio_ids(user_input or {})}
        
        # Get custom mapping if it was set in previous step
        custom_mapping = getattr(self, '_custom_mapping', {})
        
        result = await _async_get_available_resources(self.hass, address, custom_mapping)
        
        if result["error"]:
            errors["base"] = RESOURCES_ERROR_MAP.get(result["error"], "unknown_error")
        
        available_resources = result["resources"]
        collector_lower = address[CONF_WASTE_COLLECTOR].lower()
        is_ximmio_collector = collector_lower in XIMMIO_COLLECTOR_IDS
        
        # An ID can change which waste types are found: let the user select from the new ones.
        resources_changed = is_ximmio_collector and set(available_resources) != set(self._shown_resources)
        self._shown_resources = available_resources

        if user_input is not None:
            if not errors and not resources_changed:
                data = {**self._address_input, **user_input}
                if is_ximmio_collector:
                    data.update(_ximmio_ids(user_input))
                _apply_icon_set(data)
                # Add custom mapping to data
                data[CONF_CUSTOM_MAPPING] = custom_mapping
                # Add Omrin credentials if provided
                omrin_creds = getattr(self, '_omrin_credentials', {})
                if omrin_creds:
                    data.update(omrin_creds)
                # Generate unique ID for this configuration entry
                data[CONF_ID] = str(uuid.uuid4())
                return self.async_create_entry(
                    title=data.get(CONF_NAME) or data[CONF_WASTE_COLLECTOR],
                    data=data,
                )
        
        # Build schema with conditional fields
        defaults = {
            CONF_RESOURCES: available_resources,
            CONF_NAME: DEFAULT_CONFIG[CONF_NAME],
            CONF_NAME_PREFIX: DEFAULT_CONFIG[CONF_NAME_PREFIX],
            CONF_DATE_FORMAT: DEFAULT_CONFIG[CONF_DATE_FORMAT],
            CONF_UPCOMING: DEFAULT_CONFIG[CONF_UPCOMING],
            CONF_DATE_ONLY: DEFAULT_CONFIG[CONF_DATE_ONLY],
            CONF_DATE_OBJECT: DEFAULT_CONFIG[CONF_DATE_OBJECT],
            CONF_LANGUAGE: DEFAULT_CONFIG[CONF_LANGUAGE],
            CONF_DAY_OF_WEEK: DEFAULT_CONFIG[CONF_DAY_OF_WEEK],
            CONF_DAY_OF_WEEK_ONLY: DEFAULT_CONFIG[CONF_DAY_OF_WEEK_ONLY],
            CONF_ALWAYS_SHOW_DAY: DEFAULT_CONFIG[CONF_ALWAYS_SHOW_DAY],
            CONF_ICON_SET: ICON_SET_MODERN,
            CONF_UPDATE_INTERVAL: DEFAULT_CONFIG[CONF_UPDATE_INTERVAL],
            CONF_ADDRESS_ID: DEFAULT_CONFIG[CONF_ADDRESS_ID],
            CONF_CUSTOMER_ID: DEFAULT_CONFIG[CONF_CUSTOMER_ID],
        }
        if user_input is not None:
            _keep_user_input(defaults, user_input)
        schema_dict = _build_resources_schema(
            available_resources, defaults, is_ximmio_collector, include_name_fields=True
        )

        return self.async_show_form(
            step_id="resources",
            data_schema=vol.Schema(schema_dict),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return AfvalbeheerOptionsFlowHandler()


class AfvalbeheerOptionsFlowHandler(config_entries.OptionsFlow):
    def __init__(self):
        self._collector = None
        self._address_input = {}
        self._custom_mapping = {}
        self._omrin_credentials = {}
        self._shown_resources = []

    @property
    def config_entry(self):
        return self.hass.config_entries.async_get_entry(self.handler)
    
    async def async_step_init(self, user_input=None):
        if user_input is not None:
            self._collector = user_input[CONF_WASTE_COLLECTOR]
            return await self.async_step_address()

        # Get current collector and find case-insensitive match
        current_collector = self.config_entry.data.get(CONF_WASTE_COLLECTOR, "")
        default_collector = current_collector
        
        # Find case-insensitive match in WASTE_COLLECTORS
        if current_collector:
            current_lower = current_collector.lower()
            for collector in WASTE_COLLECTORS:
                if collector.lower() == current_lower:
                    default_collector = collector
                    break

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema({
                vol.Required(CONF_WASTE_COLLECTOR, default=default_collector): vol.In(WASTE_COLLECTORS),
            }),
        )

    async def async_step_address(self, user_input=None):
        collector = self._collector
        collector_lower = collector.lower()
        show_city = collector_lower == "limburg.net"
        show_street = collector_lower in ["limburg.net", "recycleapp"]

        # Combine current data and options to get all current values
        current = {**self.config_entry.data, **self.config_entry.options}

        schema_dict = {
            vol.Required(CONF_POSTCODE, default=current.get(CONF_POSTCODE)): str,
            vol.Required(CONF_STREET_NUMBER, default=current.get(CONF_STREET_NUMBER)): str,
            _optional_text(CONF_SUFFIX, current.get(CONF_SUFFIX, DEFAULT_CONFIG[CONF_SUFFIX])): str,
        }
        if show_city:
            schema_dict[vol.Required(CONF_CITY_NAME, default=current.get(CONF_CITY_NAME, ""))] = str
        if show_street:
            schema_dict[vol.Required(CONF_STREET_NAME, default=current.get(CONF_STREET_NAME, ""))] = str

        if user_input is not None:
            self._address_input = {CONF_WASTE_COLLECTOR: self._collector, CONF_SUFFIX: "", **user_input}
            if self._collector == "Omrin":
                return await self.async_step_omrin_credentials()
            return await self.async_step_mapping()

        return self.async_show_form(step_id="address", data_schema=vol.Schema(schema_dict))

    async def async_step_omrin_credentials(self, user_input=None):
        """Optional credentials step for Omrin users."""
        errors = {}
        current = {**self.config_entry.data, **self.config_entry.options}

        if user_input is not None:
            self._omrin_credentials = {CONF_EMAIL: "", CONF_PASSWORD: "", **user_input}
            return await self.async_step_mapping()

        schema_dict = {
            _optional_text(CONF_EMAIL, current.get(CONF_EMAIL, "")): selector.TextSelector(
                selector.TextSelectorConfig(type=selector.TextSelectorType.EMAIL)
            ),
            _optional_text(CONF_PASSWORD, current.get(CONF_PASSWORD, "")): selector.TextSelector(
                selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
            ),
        }

        return self.async_show_form(
            step_id="omrin_credentials",
            data_schema=vol.Schema(schema_dict),
            errors=errors,
        )

    async def async_step_mapping(self, user_input=None):
        """Handle the custom mapping step for options flow."""
        errors = {}
        current = {**self.config_entry.data, **self.config_entry.options}
        
        if user_input is not None:
            # Check if user wants to use custom mapping
            use_custom_mapping = user_input.get("use_custom_mapping", False)
            
            if use_custom_mapping and CONF_CUSTOM_MAPPING in user_input:
                # Validate and parse custom mapping JSON
                try:
                    mapping_str = user_input[CONF_CUSTOM_MAPPING].strip()
                    if mapping_str == "":
                        self._custom_mapping = {}
                    else:
                        self._custom_mapping = json.loads(mapping_str)
                except json.JSONDecodeError:
                    errors["base"] = "invalid_custom_mapping"
                    
                    # Re-show form with error
                    schema_dict = {
                        vol.Required("use_custom_mapping", default=True): selector.BooleanSelector(),
                        vol.Optional(CONF_CUSTOM_MAPPING, default=mapping_str): selector.TextSelector(
                            selector.TextSelectorConfig(
                                multiline=True,
                                type=selector.TextSelectorType.TEXT
                            )
                        ),
                    }
                    
                    return self.async_show_form(
                        step_id="mapping",
                        data_schema=vol.Schema(schema_dict),
                        errors=errors,
                    )
            elif use_custom_mapping and CONF_CUSTOM_MAPPING not in user_input:
                # User wants custom mapping but form doesn't have the field yet
                current_mapping = current.get(CONF_CUSTOM_MAPPING, {})
                if isinstance(current_mapping, dict):
                    current_mapping_str = json.dumps(current_mapping, indent=2) if current_mapping else "{}"
                else:
                    current_mapping_str = str(current_mapping)
                    
                # Show the form with the custom mapping field
                schema_dict = {
                    vol.Required("use_custom_mapping", default=True): selector.BooleanSelector(),
                    vol.Optional(CONF_CUSTOM_MAPPING, default=current_mapping_str): selector.TextSelector(
                        selector.TextSelectorConfig(
                            multiline=True,
                            type=selector.TextSelectorType.TEXT
                        )
                    ),
                }
                
                return self.async_show_form(
                    step_id="mapping",
                    data_schema=vol.Schema(schema_dict),
                    errors=errors,
                )
            else:
                # No custom mapping
                self._custom_mapping = {}
            
            # Proceed to resource selection
            return await self.async_step_resources()
        
        # Check if we have existing custom mapping
        current_mapping = current.get(CONF_CUSTOM_MAPPING, {})
        has_current_mapping = bool(current_mapping)
        
        # Show the initial custom mapping form
        schema_dict = {
            vol.Required("use_custom_mapping", default=has_current_mapping): selector.BooleanSelector(),
        }
        
        return self.async_show_form(
            step_id="mapping",
            data_schema=vol.Schema(schema_dict),
            errors=errors,
        )

    async def async_step_resources(self, user_input=None):
        errors = {}
        # Get custom mapping if it was set in previous step
        custom_mapping = getattr(self, '_custom_mapping', {})
        
        current = {**self.config_entry.data, **self.config_entry.options}
        address = {**self._address_input, **_ximmio_ids(current if user_input is None else user_input)}
        result = await _async_get_available_resources(self.hass, address, custom_mapping)
        
        if result["error"]:
            errors["base"] = RESOURCES_ERROR_MAP.get(result["error"], "unknown_error")
        
        available_resources = result["resources"]
        collector_lower = self._address_input[CONF_WASTE_COLLECTOR].lower()
        is_ximmio_collector = collector_lower in XIMMIO_COLLECTOR_IDS
        
        # Handle case-insensitive resource matching for current resources
        current_resources = current.get(CONF_RESOURCES, [])
        if available_resources and current_resources:
            # Create case-insensitive mapping
            resource_mapping = {res.lower(): res for res in available_resources}
            
            # Map current resources to correct case
            matched_resources = []
            for current_res in current_resources:
                current_res_lower = current_res.lower()
                if current_res_lower in resource_mapping:
                    matched_resources.append(resource_mapping[current_res_lower])
                else:
                    # Keep original if no match found
                    matched_resources.append(current_res)
            
            current[CONF_RESOURCES] = matched_resources

        # An ID can change which waste types are found: let the user select from the new ones.
        resources_changed = is_ximmio_collector and set(available_resources) != set(self._shown_resources)
        self._shown_resources = available_resources

        if user_input is not None:
            if not errors and not resources_changed:
                data = {**self._address_input, **user_input}
                if is_ximmio_collector:
                    data.update(_ximmio_ids(user_input))
                _apply_icon_set(data)
                # Add custom mapping to data
                data[CONF_CUSTOM_MAPPING] = custom_mapping
                # Add Omrin credentials if provided
                omrin_creds = getattr(self, '_omrin_credentials', {})
                if omrin_creds:
                    data.update(omrin_creds)
                
                # Check if custom mapping changed and clean up old entities if needed
                old_mapping = self.config_entry.options.get(CONF_CUSTOM_MAPPING, self.config_entry.data.get(CONF_CUSTOM_MAPPING, {}))
                if old_mapping != custom_mapping:
                    await self._cleanup_entities_on_mapping_change(old_mapping, custom_mapping)
                
                return self.async_create_entry(title="", data=data)

        # Build schema with conditional fields
        defaults = {
            CONF_RESOURCES: current.get(CONF_RESOURCES, available_resources),
            CONF_DATE_FORMAT: current.get(CONF_DATE_FORMAT, DEFAULT_CONFIG[CONF_DATE_FORMAT]),
            CONF_UPCOMING: current.get(CONF_UPCOMING, DEFAULT_CONFIG[CONF_UPCOMING]),
            CONF_DATE_ONLY: current.get(CONF_DATE_ONLY, DEFAULT_CONFIG[CONF_DATE_ONLY]),
            CONF_DATE_OBJECT: current.get(CONF_DATE_OBJECT, DEFAULT_CONFIG[CONF_DATE_OBJECT]),
            CONF_LANGUAGE: _default_language(current),
            CONF_DAY_OF_WEEK: current.get(CONF_DAY_OF_WEEK, DEFAULT_CONFIG[CONF_DAY_OF_WEEK]),
            CONF_DAY_OF_WEEK_ONLY: current.get(CONF_DAY_OF_WEEK_ONLY, DEFAULT_CONFIG[CONF_DAY_OF_WEEK_ONLY]),
            CONF_ALWAYS_SHOW_DAY: current.get(CONF_ALWAYS_SHOW_DAY, DEFAULT_CONFIG[CONF_ALWAYS_SHOW_DAY]),
            CONF_ICON_SET: _icon_set_from_config(current),
            CONF_UPDATE_INTERVAL: current.get(CONF_UPDATE_INTERVAL, DEFAULT_CONFIG[CONF_UPDATE_INTERVAL]),
            CONF_ADDRESS_ID: current.get(CONF_ADDRESS_ID, DEFAULT_CONFIG[CONF_ADDRESS_ID]),
            CONF_CUSTOMER_ID: current.get(CONF_CUSTOMER_ID, DEFAULT_CONFIG[CONF_CUSTOMER_ID]),
        }
        # CONF_NAME/CONF_NAME_PREFIX are intentionally excluded here (include_name_fields=False):
        # they cannot be changed once the entry exists, since they are part of the unique_id.
        if user_input is not None:
            _keep_user_input(defaults, user_input)
        schema_dict = _build_resources_schema(
            available_resources, defaults, is_ximmio_collector, include_name_fields=False
        )

        return self.async_show_form(
            step_id="resources",
            data_schema=vol.Schema(schema_dict),
            errors=errors,
        )
    
    async def _cleanup_entities_on_mapping_change(self, old_mapping, new_mapping):
        """Clean up entities when custom mapping changes."""
        from homeassistant.helpers import entity_registry as er
        
        # Only clean up if mapping actually changed
        if old_mapping == new_mapping:
            return
            
        _LOGGER.info("Custom mapping changed from %s to %s, cleaning up old entities", old_mapping, new_mapping)
        
        entity_registry = er.async_get(self.hass)
        current_config = {**self.config_entry.data, **self.config_entry.options}
        
        # Find entities that belong to this config entry
        entities_to_remove = []
        for entity in entity_registry.entities.values():
            if (entity.domain == "sensor" and 
                entity.platform == DOMAIN and 
                entity.config_entry_id == self.config_entry.entry_id):
                
                # Check if this entity was created with old custom mapping
                should_remove = self._entity_uses_old_mapping(entity, old_mapping, new_mapping, current_config)
                if should_remove:
                    entities_to_remove.append(entity.entity_id)
                    _LOGGER.info("Marking entity for removal: %s (unique_id: %s)", entity.entity_id, entity.unique_id)
        
        # Remove the entities
        removed_count = 0
        for entity_id in entities_to_remove:
            try:
                _LOGGER.info("Removing entity with old custom mapping: %s", entity_id)
                entity_registry.async_remove(entity_id)
                removed_count += 1
            except KeyError as e:
                _LOGGER.error("Failed to remove entity %s: %s", entity_id, e)
        
        if removed_count > 0:
            _LOGGER.info("Removed %d entities due to custom mapping change", removed_count)
            # Small delay to ensure registry is updated
            import asyncio
            await asyncio.sleep(0.1)
    
    def _entity_uses_old_mapping(self, entity, old_mapping, new_mapping, current_config):
        """Check if an entity was created using old custom mapping."""
        # If there was no old mapping, don't remove anything
        if not old_mapping:
            return False
            
        # If new mapping is the same as old, don't remove
        if old_mapping == new_mapping:
            return False
            
        # If custom mapping was completely removed (new_mapping is empty),
        # remove all entities that were created with custom mapping
        if not new_mapping:
            # Check if entity name/unique_id contains any old mapped values
            entity_name_lower = entity.entity_id.lower()
            unique_id_lower = (entity.unique_id or "").lower()
            
            for original_type, mapped_name in old_mapping.items():
                mapped_name_formatted = mapped_name.lower().replace(" ", "_").replace("-", "_")
                # If the entity contains the old custom mapped name, it should be removed
                if (mapped_name_formatted in entity_name_lower or 
                    mapped_name_formatted in unique_id_lower):
                    return True
        else:
            # Custom mapping changed - check if this specific entity's mapping changed
            entity_name_lower = entity.entity_id.lower() 
            unique_id_lower = (entity.unique_id or "").lower()
            
            for original_type, old_mapped_name in old_mapping.items():
                old_mapped_formatted = old_mapped_name.lower().replace(" ", "_").replace("-", "_")
                
                # If this entity was created with the old mapping for this waste type
                if (old_mapped_formatted in entity_name_lower or 
                    old_mapped_formatted in unique_id_lower):
                    
                    # Check if the mapping for this waste type changed
                    new_mapped_name = new_mapping.get(original_type, original_type)
                    new_mapped_formatted = new_mapped_name.lower().replace(" ", "_").replace("-", "_")
                    
                    # If the mapping changed, remove the old entity
                    if old_mapped_formatted != new_mapped_formatted:
                        return True
        
        return False
