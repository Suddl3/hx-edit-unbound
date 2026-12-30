"""TONE3000 in the Workbench: the site in a view of the app's own, the tone picked there into the library on this PC, and from
there to the Floor's store when asked. The site, its sign-in and the downloads are parts/tonesite.py.

As in HX Edit Unbound: on a Floor with a capture store a picked tone is not played on a block first, it is kept, then sent. On one
whose NAM blocks play IR slots it is heard on a block (previewdesk.py) and kept only when asked."""
from __future__ import annotations

import logging
import tempfile
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any, Optional
from urllib.parse import parse_qs, urlsplit

from .area import Area
from .capturestore import NO_FLOOR, NO_SAYING
from .editor import module
from .errors import in_words
from .newest import Newest
from .previewdesk import Caught, PreviewDesk
from .toolfetch import CONVERTER
from .view import SessionView
from .words import said

log = logging.getLogger(__name__)
MOST = 20                                               # tones of this session that are listed
READY = "Pick a tone on the site: it goes to your NAM library. Then choose a version and Put on Floor."
HEAR = "Pick a tone on the site to hear it on a NAM block. Nothing is saved until you say so."
NOT_MADE = "The tone was not made ready: the NAM converter is not on this PC. Pick a profile to be asked again."
NO_KEY = "TONE3000 needs your Publishable Key. Put it in File > Preferences, then try again here."


class _Selection:
    """One visit of the site, until a tone is picked, it is closed or another one starts. is_set: as tonesite.select_tone asks."""

    def __init__(self) -> None:
        self._over = threading.Event()
        self.is_set, self.stop = self._over.is_set, self._over.set


class ToneArea(Area):
    """library: a nam_library.Library. floor(): (its floor_firmware.FloorFirmware or None, its LiveStore or None). put(identity,
    version): sends a capture of the library to the Floor's store. key(): the user's publishable key, or ''. desk: for a Floor whose NAM
    blocks play IR slots. need: ToolDesk's, for the converter."""

    def __init__(self, library: Any, floor: Callable[[], tuple], put: Callable[[str, str], None], key: Callable[[], str],
                 desk: Optional[PreviewDesk] = None, need: Callable[..., bool] = lambda *asked: True):
        super().__init__()
        self._need = need
        self._library, self._floor, self._put, self._key, self._desk = library, floor, put, key, desk
        self._by_slot = False                           # the Floor there, or there last, plays its Lites from IR slots
        self.own = {"tool": self._open, "toolClose": lambda page, value: self._close(), "tray": self._tray}
        self._lock, self._send_data = threading.RLock(), Newest(self._post_data)
        self._visit: Optional[_Selection] = None
        self._tray_items: list[dict] = []
        self._tone: Optional[tuple] = None              # (tone, its profiles, the token) picked last
        self._chosen: Optional[int] = None              # the profile of it that was taken
        self._trial, self._said, self._busy, self._failed = 0, "", False, False
        self._work = threading.Lock()                   # one download at a time
        self._drawing = threading.Event()
        library.subscribe(self.changed)                 # (a send to the Floor tells its progress there)

    def state(self, view) -> dict:
        # (the app's view of the site has no button of its own)
        return {"canPopOut": True, **(self._desk.state() if self._desk else {})}

    def attached(self) -> None:
        if self._desk:
            self._desk.attach(self.session, self._from_desk, self._in_slot, self.say, lambda message: self.post(message, "workbench"))

    def seen(self, view: SessionView) -> None:
        if self._desk:
            if view.connected and (firmware := view.firmware or self._floor()[0]) is not None:
                self._by_slot = self._desk.fits(firmware)
            self._desk.seen(view)

    def first(self, page: str) -> list[dict]:
        return [self._desk.names()] if self._desk and page == "workbench" else []

    def close(self) -> None:
        if self._visit:
            self._visit.stop()
        if self._desk:
            self._desk.close()

    # -- from the page
    def _open(self, page: str, value: Any) -> None:
        if isinstance(value, dict) and value.get("name") == "tone":
            self._visit_site()

    def _close(self) -> None:
        with self._lock:
            if self._visit:
                self._visit.stop()
            self._visit = self._tone = self._chosen = None
            self._tray_items = []
            self._said, self._busy, self._failed = "", False, False
        if self._desk:
            self._desk.leave()
        self.send({"type": "tone", "do": "close"})

    def _tray(self, page: str, value: Any) -> None:
        value = value if isinstance(value, dict) else {}
        do, id = value.get("do"), value.get("id")
        if do == "retry":
            self._visit_site()
        elif do == "profile" and self._tone and type(id) is int:
            tone, models, token = self._tone
            if any(model["id"] == id for model in models):
                self._thread(self._take, tone, models, token, id)
        elif do == "end" and self._desk:
            self._desk.stop()
        elif do == "target" and self._desk and self._by_slot:
            self._desk.aim(value.get("dsp"), id)
        elif do == "preview" and self._desk:
            self._desk.again()
        elif do == "replace" and self._desk:
            self._desk.agreed(value.get("slot"))
        elif do == "save" and self._desk:
            self._desk.load(value.get("trial"), value.get("slot"), self._keep)
        elif do == "keep" and self._desk:
            self._thread(self._keep_aloud, value.get("trial"))
        elif do in ("put", "full"):
            version = "full" if do == "full" else value.get("variant")
            if self._desk and value.get("trial") in self._desk.caught:
                self._keep(value.get("trial"))
            kept = next((item for item in self._tray_items if item["trial"] == value.get("trial") and item.get("libId")), None)
            if kept and version in module("capture_facts").TONE_PUT_VARIANTS:
                self._put(kept["libId"], version)
        elif do == "source" and self._tone:
            self.send({"type": "tone", "do": "outside", "url": module("tonesite").tone_url(self._tone[0])})

    # -- the site
    def _visit_site(self) -> None:
        with self._lock:
            if self._visit:
                self._visit.stop()
            self._visit = visit = _Selection()
        self._thread(self._select, visit)

    def _select(self, visit: _Selection) -> None:
        """Until the site is closed: each tone picked is taken, and the site is there for the next."""
        self._tell(HEAR if self._by_slot else READY)
        site, key = module("tonesite"), self._key()
        if not key:
            self._tell(NO_KEY, failed=True)
            return
        try:
            while not visit.is_set():
                picked = site.select_tone(key, visit, open_browser=lambda url: self._show(url, visit))
                if picked is None:
                    if not visit.is_set():              # (cancelled on the site)
                        self._tell(site.CANCELLED_TEXT, failed=True)
                    return
                self._tell("Reading the tone…", busy=True)
                tone, models = site.get_tone(*picked)
                with self._lock:
                    if visit.is_set():
                        return
                    self._tone, self._chosen = (tone, models, picked[1]), None
                if len(models) == 1:
                    self._thread(self._take, tone, models, picked[1], models[0]["id"])
                else:
                    self._tell(site.CHOOSE_MODEL_TEXT)
        except (site.ToneError, OSError, ValueError, KeyError, TypeError) as error:
            log.warning("TONE3000: %s", type(error).__name__)
            if not visit.is_set():
                self._tell(said(str(error)) if isinstance(error, site.ToneError) else "TONE3000 gave an answer this editor cannot read.", failed=True)

    def _show(self, url: str, visit: _Selection) -> bool:
        if visit.is_set():
            return False
        self.send({"type": "tone", "do": "open", "url": url, "callback": parse_qs(urlsplit(url).query)["redirect_uri"][0]})
        return True

    # -- a profile
    def _go_on(self, *taken: Any) -> None:
        if self._visit:                                 # (else the page was closed meanwhile)
            self._take(*taken)

    def _take(self, tone: dict, models: list, token: str, id: int) -> None:
        if not self._need((CONVERTER,), "Making a tone ready", lambda: self._thread(self._go_on, tone, models, token, id),
                          lambda: self._tell(NOT_MADE)):
            return
        site = module("tonesite")
        at = next(n for n, model in enumerate(models) if model["id"] == id)
        model, key = models[at], f"{tone.get('id')}:{id}"
        name = site.shown_name(tone, model)
        gear = tone.get("gear", "")
        with self._lock:
            self._trial += 1
            item = {"key": key, "name": name, "gear": gear, "icon": module("capture_facts").capture_icon(name, gear), "state": "getting",
                    "slot": None, "kept": False, "trial": self._trial, "text": ""}
            self._tray_items.insert(0, item)
        self._tell(site.DOWNLOADING_TEXT, busy=True)
        try:
            with self._work, tempfile.TemporaryDirectory(prefix="hxu-tone-", ignore_cleanup_errors=True) as folder:
                made = Path(site.prepare_model(model, token, folder, module("floor_lite_store").converter_path()))
                caught = Caught(item["trial"], name, gear, site.tone_url(tone), made.stem,
                                (Path(folder) / "captures" / (made.stem + ".nam")).read_bytes(), made.read_bytes())
                heard = self._by_slot
                identity = None if heard else caught.keep(self._library, Path(folder))
            site.remember_link(id, site.tone_url(tone))
        except Exception as error:
            log.warning("a TONE3000 profile: %s", type(error).__name__)
            item.update(state="failed", text=said(str(error)) if isinstance(error, (site.ToneError, ValueError)) else "It could not be made ready.")
            self._tell(item["text"])
            return
        with self._lock:
            self._tray_items = [other for other in self._tray_items if other["key"] != key or other is item][:MOST]
            item.update(state="ready", **({} if heard else {"kept": True, "noPreview": True, "libId": identity}))
            if heard and self._visit:
                self._desk.caught[caught.trial] = caught
            if self._tone and self._tone[0] is tone:
                self._chosen = at
        self._tell("")
        if heard:
            self._desk.play(caught.trial)

    # -- a capture that is only heard yet
    def _keep(self, trial: int) -> None:
        """On this PC: nothing changes on the Floor."""
        with tempfile.TemporaryDirectory(prefix="hxu-tone-", ignore_cleanup_errors=True) as folder:
            identity = self._desk.caught[trial].keep(self._library, Path(folder))
        with self._lock:
            for item in self._tray_items:
                if item["trial"] == trial:
                    item.update(kept=True, libId=identity)

    def _keep_aloud(self, trial: Any) -> None:
        if trial not in self._desk.caught:
            return
        try:
            self._keep(trial)
        except (OSError, ValueError) as error:
            self._tell(f"It could not be kept: {in_words(error)}.")
        else:
            self._tell("Saved to your NAM library on this PC. Nothing changed on the Floor.")

    def _in_slot(self, trial: int, slot: int) -> None:
        for item in self._tray_items:
            if item["trial"] == trial:
                item.update(state="floor", slot=slot)

    def _from_desk(self, text: Optional[str], busy: bool) -> None:
        if text is None:
            self.changed()
        else:
            self._tell(text, busy)

    # -- to the page
    def changed(self) -> None:
        """The library, or what is known of the Floor's store, is another now. From any thread."""
        if self._visit and not self._drawing.is_set():
            self._drawing.set()
            self._thread(self._again)

    def _again(self) -> None:
        self._drawing.clear()
        if self._visit:
            self._tell(None)

    def _tell(self, said: Optional[str], busy: bool = False, failed: bool = False) -> None:
        with self._lock:
            if self._visit is None:                     # (closed meanwhile: a download still ends in the library, but unsaid)
                return
            if said is not None:                        # (None: the line stays, whatever it is by now)
                self._said, self._busy, self._failed = said, busy, failed
        self._send_data()

    def _post_data(self) -> None:
        with self._lock:
            if self._visit is None:
                return
            data = self._data()
        self.post({"type": "session", "kind": "tone", "data": data}, "workbench")

    def _data(self) -> dict:
        """The side panel's, as TonePreview makes it for a Floor with a capture store."""
        pages, facts = module("capture_facts"), module("floor_firmware")
        firmware, live = self._floor()
        listed = live.listing()[0] if live else None
        last = next((item for item in self._tray_items if item["state"] == "ready"), None)
        picked = None
        if self._tone:
            tone, models, _ = self._tone
            picked = {"title": str(tone.get("title") or "TONE3000 tone"), "gear": str(tone.get("gear") or ""), "profile": self._chosen,
                      "profiles": [{"id": model["id"], "name": str(model.get("name") or "")} for model in models[:40]]}
        offer = pages.card_floor_store(firmware, live, listed, self._library)
        # (always there: without it the page offers an IR slot, and Stop for a preview that does not exist)
        why = facts.lite_store_status(firmware, "original") if firmware else ("unknown", NO_SAYING if live else NO_FLOOR)
        offer["lite"] = dict(zip(("state", "words"), why))
        if last and last.get("libId") and facts.version_store(firmware):
            number = module("floor_amps").number_of(self._library.entries().get(last["libId"]) or {})
            if number is not None:                      # (every version of an amp goes to its number)
                own = {f"{last['libId']}:{version}": number for version in module("capture_facts").TONE_PUT_VARIANTS}
                offer["ownFree"] = {**(offer.get("ownFree") or {}), **own}
        by_slot = {}
        if self._desk and self._by_slot:
            by_slot = self._desk.data()
            last = next((item for item in self._tray_items if item["trial"] == by_slot["trial"]), None)
            offer.pop("lite")
        return {"tray": [dict(item) for item in self._tray_items], "text": self._said, "said": self._said, "busy": self._busy,
                "trial": last["trial"] if last else None, "current": last["key"] if last else None, "free_slots": [], "bound": False,
                "choices": [], "target": None, "ask": False, "none": False, "preview": False, "tone": picked, "storeBuild": True,
                "replace": [], "can_retry": self._failed, "full": offer,
                "keptVersions": pages.kept_versions(self._library, {"id": last["libId"]}) if last and last.get("libId") else [], **by_slot}

    def _thread(self, do: Callable, *given: Any) -> None:
        threading.Thread(target=do, args=given, name="tone", daemon=True).start()
