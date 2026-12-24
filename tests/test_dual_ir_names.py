"""A dual IR (IR 1024 Dual) has two IR selects, IR Select A (Index) and IR Select B (Index_1), both of display
ir_select. The Workbench named only Index's choices from the Floor's IRs, so IR Select B's list showed only "-" (seen on
a Floor 2026-12-18, #86). Both are named now. Read from the page and the shared controls; nothing is run."""
from pathlib import Path
import unittest

SRC = Path(__file__).resolve().parents[1] / 'src'


class DualIrNames(unittest.TestCase):
    def test_both_ir_selects_list_the_floors_irs_by_name(self):
        page = (SRC / 'workbench.html').read_text(encoding='utf-8')
        self.assertIn("const irSelect = p => (p.id === 'Index' || p.display === 'ir_select') && !!current() && isIr(current());", page)
        # (IR Select B's own value marks its place in the list, not IR Select A's slot)
        self.assertIn("now = p.id === 'Index' ? current().slot : other;", page)

    def test_both_show_the_irs_name(self):
        controls = (SRC / 'pane_controls.js').read_text(encoding='utf-8')
        self.assertIn("if ((p.id === 'Index' || p.display === 'ir_select') && typeof slotLabel === 'function')", controls)


if __name__ == '__main__':
    unittest.main()
