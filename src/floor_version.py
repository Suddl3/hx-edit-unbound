"""Whether the Floor's firmware is what this editor was made for: one line in the Workbench, and an entry in its menu.

The Floor's answer to the identify question (floor_firmware.ask_floor, editor command 0x4f) lists what its firmware has;
it carries no release number, so two builds with the same parts look the same here:

    stock     it refused the question: Line 6's own firmware, or an HX Unbound build from before the question existed
    older     HX Unbound firmware without a part every build of the firmware builder has now (the settings table), or
              with a capture store of an older format
    newer     an answer or a capture store in a newer format than this editor knows
    current   everything this editor uses

No answer (no Floor, the first minute after it is switched on) is None: workbench.firmware_notice speaks then.
Nothing here writes to the Floor. Firmware is built on the builder's own page, from the player's own Line 6 file, and
installed with Line 6 Updater; the editor only opens that page.
"""
BUILDER = 'https://suddl3.github.io/hx-unbound-floor/floor-web/'
SEEN = 'firmwareLineSeen'                # settings.json: the state whose line was answered with OK
REFUSED = 'refused'

LINES = {
    'stock': ("This Floor runs Line 6's own firmware, or a very early HX Unbound one. The NAM blocks need HX Unbound firmware.",
              'Get the firmware'),
    'older': ("The Floor's HX Unbound firmware is older than this editor expects, so some parts of the editor stay off.",
              'Get the new firmware'),
    'newer': ("The Floor's firmware is newer than this editor knows. Update HX Edit Unbound.", None),
}
CLASSIC = {
    'stock': "The Floor runs Line 6's own firmware, or a very early Unbound one. More in the Workbench.",
    'older': "The Floor's Unbound firmware is older than this editor expects. More in the Workbench.",
    'newer': "The Floor's firmware is newer than this editor knows. Update HX Edit Unbound.",
}
MENU = {
    'stock': "Line 6's own, or a very early HX Unbound one. Opens the firmware builder",
    'older': 'Older than this editor expects. Opens the firmware builder',
    'newer': 'Newer than this editor knows: update HX Edit Unbound',
    'current': 'Has what this editor needs. Opens the firmware builder',
    None: 'The Floor did not answer at the start. Opens the firmware builder',
}


def standing(said, firmware=None):
    """'stock', 'older', 'newer', 'current' or None, from what the Floor said (REFUSED, its answer with text as text, or
    None) and the profile made of it."""
    from floor_store_contract import IDENTIFY_FMT
    if said == REFUSED:
        return 'stock'
    if not isinstance(said, dict) or type(said.get('fmt')) is not int:
        return None
    side = getattr(firmware, 'store_update', None)
    if said['fmt'] > IDENTIFY_FMT or side == 'editor':
        return 'newer'
    table = said.get('set')
    if side == 'floor' or not (isinstance(table, (bytes, bytearray)) and table):
        return 'older'
    return 'current'


class Check:
    """This launch's answer: ``said`` goes to floor_firmware.detect, ``view()`` to the Workbench's options."""

    def __init__(self):
        self.heard = self.state = None

    def said(self, answer):
        self.heard = answer

    def settle(self, firmware):
        self.state = standing(self.heard, firmware)
        return self.state

    def view(self, settings=None):
        """{'state', 'menu', 'text', 'button'}: text is '' where there is nothing to say, or it was answered with OK."""
        if settings is None:
            import nam_catalog
            settings = nam_catalog.load_settings()
        text, button = LINES.get(self.state, ('', None))
        if settings.get(SEEN) == self.state:
            text = ''
        return {'state': self.state, 'menu': MENU[self.state], 'text': text, 'button': button if text else None}

    def classic(self, settings=None):
        """The line's short form for HX Edit's own window (Classic has no page to show it on, only the DSP meter's
        few-second notice of 120 characters), or '' where view() has none."""
        return CLASSIC.get(self.state, '') if self.view(settings)['text'] else ''

    def act(self, value, browse=None, save=None):
        """The page's buttons: 'builder' opens the firmware builder, 'ok' puts the line away until the state changes."""
        if value == 'builder':
            if browse is None:
                import webbrowser
                browse = webbrowser.open
            browse(BUILDER)
        elif value == 'ok' and self.state in LINES:
            if save is None:
                import nam_catalog
                save = nam_catalog.save_setting
            save(SEEN, self.state)
        else:
            return False
        return True
