from homeassistant.config_entries import ConfigFlow


class PadFlow(ConfigFlow, domain="king_smith"):
    async def async_step_user(self, user_input=None):
        return self.async_create_entry(title="WalkingPad", data={})
