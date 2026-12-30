"""Optimize: a lighter version of one library capture, kept beside the original (nam_library.VERSIONS).

Only the NAM Pedal version exists so far: helix-lt-nam's tools/nam_pedal.py fits a small fixed model
(four FIRs and three curves) to a pedal capture in about half a minute. It plays in a NAM Pedal block,
which the Floor firmware does not have yet, so a version can be made and kept here but not used on the
Floor until it does (PRODUCT-VISION "Optimize: versions of one capture"). Amps get a layer-skipping
"Light" version once that firmware exists.
"""

from hashlib import sha256
import os
from pathlib import Path

# Gear types a pedal fit suits (upstream: boosts and overdrives 0.4-1.7% error, a fuzz 6%; amps 10-18%).
PEDAL_GEARS = {'pedal'}
FITTER = 'nam_pedal.py'                # beside nam2ir.py / nam_refine.py in helix-lt-nam's tools


def version_for(gear):
    """The version Optimize makes for a capture of this gear type, or None (no fit suits it yet)."""
    return 'pedal' if (gear or '').lower() in PEDAL_GEARS else None


def fit_folder(converter):
    """helix-lt-nam-fit beside the converter's checkout (converter = <parent>/helix-lt-nam/tools/nam2ir.py); when there is
    none, the folder HX_EDIT_NAM_FIT_DIR names (a program whose own folder is not for writing)."""
    beside, named = Path(converter).resolve().parents[:3][-1] / 'helix-lt-nam-fit', os.environ.get('HX_EDIT_NAM_FIT_DIR')
    return Path(named) if named and not (beside / 'tools').is_dir() else beside


def fitter_path(converter):
    """The fitter: a pinned helix-lt-nam-fit tool set beside helix-lt-nam when the build has one (its
    helpers are newer than the converter's), else next to the converter."""
    pinned = fit_folder(converter) / 'tools' / FITTER
    return pinned if pinned.is_file() else Path(converter).with_name(FITTER)


def converter_id(fitter):
    """A short id of the fitter that made a version: a new fitter can be told from the one before."""
    name = Path(fitter).stem
    try:
        return name + ' ' + sha256(Path(fitter).read_bytes()).hexdigest()[:12]
    except OSError:
        return name


LIGHT_KEY, LIGHT_LAYERS, LIGHT_STEPS = 'light16', 16, 3000   # a Light version: 16 of 23 layers, Standard training
# The layer versions (nam_library.VERSIONS): key -> (layers, the Floor block that plays them). Lighter = 14 of 23.
LAYER_VERSIONS = {'light16': (16, 'HD2_AmpNAMLite16'), 'light14': (14, 'HD2_AmpNAMLite14')}


def light_trainer(converter):
    """nam_refine.py, beside the fitter (the pinned helix-lt-nam-fit tools when the build has them)."""
    return fitter_path(converter).with_name('nam_refine.py')
