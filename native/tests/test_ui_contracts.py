"""Guard the Create page's two-column production panel and webcam picker lifecycle."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
MAIN = (ROOT / "native" / "ui" / "Main.qml").read_text(encoding="utf-8")
CAMERA = (ROOT / "native" / "ui" / "CameraDialog.qml").read_text(encoding="utf-8")


class MainScreenContracts(unittest.TestCase):
    def test_create_page_has_a_real_right_hand_production_column(self):
        heading = MAIN.index('Heading{text:"Производство"')
        panel = MAIN.rfind("Rectangle {", 0, heading)
        panel_source = MAIN[panel:heading]
        self.assertIn("Layout.preferredWidth: Math.max(420,Math.round((win.width-40)*.54))", panel_source)
        self.assertIn("Layout.minimumWidth: 420", panel_source)
        self.assertIn('model:["Все","В работе","Готово"]', MAIN)
        self.assertIn('text:"Папка видео"', MAIN)

    def test_left_create_form_keeps_its_compact_column(self):
        scroll = MAIN.index("id:productionScroll")
        panel = MAIN.rfind("Rectangle {", 0, scroll)
        panel_source = MAIN[panel:scroll]
        self.assertIn("Layout.preferredWidth: Math.max(420,Math.round((win.width-36)*.44))", panel_source)
        self.assertIn("Layout.minimumWidth:420", panel_source)

    def test_manual_webcam_dialog_does_not_cancel_during_open_animation(self):
        compact = "".join(CAMERA.split())
        self.assertIn("functionrequestFrame()", compact)
        self.assertIn("if(visible)requestFrame()elseopen()", compact)
        self.assertIn("onOpened:{standardButton(Dialog.Ok).enabled=false;root.requestFrame()}", compact)
        self.assertIn("functiononCameraQueued(t,id){if(t!==root.token){backend.cancelCamera(id);return}", compact)
        self.assertIn("backend.requestCamera(Object.assign({},requestSource,{start_seconds:frameSeconds,webcam_hint:requestHint}),token)", compact)


if __name__ == "__main__":
    unittest.main()
