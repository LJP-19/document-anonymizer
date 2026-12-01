"""Packaging entry point, shared by every platform (spec sections 5, 65, 77).

One script builds on all three OSes so the Windows and macOS builds can never
drift apart. Everything the application needs at runtime - the spaCy model, the
rule files - is collected into the bundle; nothing is downloaded when the user
runs the app (spec sections 4 and 67).
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.version import APP_NAME, __version__  # noqa: E402

BUNDLE_NAME = "DocumentAnonymizer"
#: en_core_web_trf is the ONLY spaCy English model this project ships in the
#: production build - never sm, never lg (spec section 67, and see CLAUDE.md
#: "en_core_web_trf is the production default now"). This constant, and the
#: torch/spacy_transformers entries added to COLLECT_ALL below, are the
#: build-time half of that decision; verify_bundle.py checks the same thing
#: after packaging.
SPACY_MODEL = "en_core_web_trf"

COLLECT_ALL = [
    "onnxruntime",
    "tokenizers",
    "openpyxl",
    SPACY_MODEL,
    "spacy",
    "spacy_legacy",
    "spacy_loggers",
    "spacy_transformers",
    # spacy_transformers declares this as a real, required dependency
    # (confirmed: `pip show spacy-transformers` lists it under Requires),
    # but it is a native-compiled package (Rust-backed, per its own PyPI
    # summary) never listed in requirements.txt at all - it only gets
    # installed transitively. PyInstaller's static import analysis cannot
    # trace into a compiled extension's own runtime imports, so it never
    # got included until a real macOS CI run - the first to get PAST the
    # long-running transformers/models os.listdir() crash - hit it
    # directly: ModuleNotFoundError: No module named 'spacy_alignments'.
    "spacy_alignments",
    # en_core_web_trf-3.7.3's ACTUAL config.cfg (verified directly, not
    # assumed) uses ONLY spacy-curated-transformers architectures
    # (RobertaTransformer.v1, LastTransformerLayerListener.v1,
    # ByteBpeEncoder.v1) for its "curated_transformer" pipeline factory -
    # never spacy_transformers' own "transformer" factory. A real macOS
    # CI run proved this directly: ValueError: [E002] Can't find factory
    # for 'curated_transformer'. spacy-curated-transformers is a REAL,
    # required dependency of the en_core_web_trf wheel itself (confirmed:
    # `pip show en-core-web-trf` lists it under Requires, alongside spacy),
    # auto-installed transitively when the model wheel installs, but never
    # explicitly bundled by PyInstaller. curated_tokenizers is a native,
    # compiled package (C++/Cython .so extensions, confirmed directly) -
    # same class of gap as spacy_alignments. curated_transformers is pure
    # Python but has its own model/tokenization subpackages, included
    # defensively given how many times a package in this exact dependency
    # tree has turned out to need explicit collection.
    "spacy_curated_transformers",
    "curated_transformers",
    "curated_tokenizers",
    # transformers is deliberately NOT listed here via --collect-all.
    # Multiple attempts at fixing its packaging through COLLECT_ALL/a
    # custom hook failed identically on real CI (see
    # buildtools/hooks/hook-transformers.py's docstring for the full
    # history). transformers now gets its own dedicated hook using
    # PyInstaller's native module_collection_mode="py" mechanism instead -
    # --collect-all and a hook's own settings are two different,
    # possibly-conflicting paths to bundle the same package, and having
    # both active for a package that has needed several real attempts to
    # get right is exactly the kind of overlap worth eliminating rather
    # than leaving as an unexamined variable.
    "torch",
    "thinc",
    "srsly",
    "catalogue",
    "cymem",
    "preshed",
    "blis",
    "murmurhash",
    "wasabi",
    "weasel",
    "confection",
    "faker",
    # First-launch LLM picker (app/llm/) genuinely needs this at runtime -
    # not a build-time-only tool like PyInstaller/pytest. psutil has
    # platform-specific compiled extensions (confirmed directly:
    # _psutil_linux.abi3.so here, equivalent native modules per platform)
    # - the same class of gap that has needed explicit COLLECT_ALL
    # treatment multiple times already in this project (spacy_alignments,
    # curated_tokenizers).
    "psutil",
    # No longer optional (previously OPTIONAL_COLLECT, bundled only if
    # installed, since no model shipped bundled and llama_cpp's wheel has
    # a documented history of being served corrupt from its CPU index).
    # The app now ALWAYS requires this - the first-launch picker
    # (app/ui/model_picker.py) is mandatory, so every build needs the
    # inference ENGINE bundled regardless of which model the user later
    # downloads. The wheel-corruption risk is handled by the multi-version
    # install fallback in the CI workflow, not by making the engine
    # itself optional - this project already learned that lesson once
    # (see CLAUDE.md's "superseded policy" history).
    "llama_cpp",
]

#: Packages that MUST NOT be bundled: this application never uses them, and
#: bundling them has caused real crashes. spacy/__init__.py unconditionally
#: imports its OWN cli/download subsystem (`spacy download <model>`, a
#: command-line tool this app never invokes - the model ships bundled, never
#: fetched at runtime), which drags in `requests`, which optionally tries
#: `chardet` before falling back to `charset_normalizer`. That fallback only
#: catches plain ImportError - but a real, reported crash showed chardet
#: failing with the SAME SystemError signature as the earlier numpy ABI
#: issue when frozen, which is NOT an ImportError and is not caught, so the
#: crash escaped all the way up through spacy's own package import and broke
#: `import spacy` entirely. chardet is never the only character-detection
#: library requests can use (charset_normalizer is its modern, preferred
#: default) and nothing else installed here imports it unguarded - excluding
#: it lets requests' existing, correct fallback logic do its job instead of
#: needing to root-cause why chardet's own frozen import is broken.
EXCLUDE_MODULES = ["chardet"]

HIDDEN_IMPORTS = [
    "pymupdf",
    "yaml",
    "app.ui.main_window",
    # 0.45.0 "Ask for a change": imported only when a document opens.
    "app.assistant",
    "app.assistant.commands",
    "app.assistant.llm_intent",
    "app.ui.assistant_panel",
]


def _data_arg(src: Path, dest: str) -> str:
    sep = ";" if os.name == "nt" else ":"
    return f"{src}{sep}{dest}"


def build(clean: bool = True) -> Path:
    dist = ROOT / "dist"
    work = ROOT / "build" / "pyinstaller"
    if clean:
        shutil.rmtree(dist, ignore_errors=True)
        shutil.rmtree(work, ignore_errors=True)

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--windowed",
        "--name",
        BUNDLE_NAME,
        "--distpath",
        str(dist),
        "--workpath",
        str(work),
        "--specpath",
        str(ROOT / "build"),
        # collect_data_files(..., include_py_files=True) is what actually
        # keeps transformers/models/*.py as loose files instead of being
        # archived into the PYZ - --collect-all alone does NOT do this (see
        # buildtools/hooks/hook-transformers.py for the full reasoning). A
        # real crash on two separate CI runs proved --collect-all alone was
        # not enough.
        "--additional-hooks-dir",
        str(ROOT / "buildtools" / "hooks"),
        "--add-data",
        _data_arg(ROOT / "resources" / "rules", "resources/rules"),
        "--add-data",
        _data_arg(ROOT / "resources" / "models", "resources/models"),
        "--add-data",
        _data_arg(ROOT / "resources" / "icons", "resources/icons"),
    ]
    for pkg in COLLECT_ALL:
        if importlib.util.find_spec(pkg) is None:
            # Better to fail here than to ship a bundle missing a runtime
            # dependency that only breaks on the user's machine.
            raise SystemExit(f"required package '{pkg}' is not installed in the build environment")
        cmd += ["--collect-all", pkg]
    for mod in HIDDEN_IMPORTS:
        cmd += ["--hidden-import", mod]
    for pkg in EXCLUDE_MODULES:
        cmd += ["--exclude-module", pkg]
    icon = ROOT / "resources" / "icons" / ("app.ico" if os.name == "nt" else "app.icns")
    if icon.exists():
        cmd += ["--icon", str(icon)]
    if sys.platform == "darwin":
        cmd += ["--osx-bundle-identifier", "solutions.turnkeyfinancial.docanonymizer"]
    cmd.append(str(ROOT / "main.py"))

    print("running:", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True, cwd=ROOT)
    if sys.platform == "darwin":
        app = dist / f"{BUNDLE_NAME}.app"
        _stamp_bundle_version(app)
        _reseal_bundle_signature(app)
    return dist


def _reseal_bundle_signature(app: Path) -> None:
    """Re-apply the ad-hoc signature PyInstaller gave the bundle, then VERIFY it.

    PyInstaller signs the .app ad-hoc; the signature covers Info.plist. Editing
    Info.plist afterwards (_stamp_bundle_version, 0.42.1) broke it, and macOS
    reports a downloaded app with a broken signature as "damaged and can't be
    opened" with no way through - every macOS release from 0.42.1 to 0.42.6.
    Up to 0.42.0 the signature was intact and the app could be opened.

    This is NOT a Developer ID signature and NOT notarization: the DMG stays
    "-UNSIGNED" and Gatekeeper still asks the user to approve it once. The
    Developer ID path (installer/macos/sign_and_package.sh) re-signs everything.
    """
    subprocess.run(["codesign", "--force", "--sign", "-", "--timestamp=none", str(app)], check=True)
    # Fail the build rather than ship a bundle macOS will call damaged.
    subprocess.run(["codesign", "--verify", "--deep", "--strict", "--verbose=2", str(app)], check=True)


def _stamp_bundle_version(app: Path) -> None:
    """PyInstaller writes no version into Info.plist, so macOS reported the
    app as "Version 0.0.0 (???)" in its crash dialog. It edits a signed file, so
    _reseal_bundle_signature must run right after it."""
    import plistlib

    plist = app / "Contents" / "Info.plist"
    if not plist.exists():
        return
    with open(plist, "rb") as fh:
        data = plistlib.load(fh)
    data["CFBundleShortVersionString"] = __version__
    data["CFBundleVersion"] = __version__
    data["NSHighResolutionCapable"] = True
    with open(plist, "wb") as fh:
        plistlib.dump(data, fh)


def make_dmg(dist: Path) -> Path:
    """macOS only. Wraps the .app in a mountable disk image."""
    app = dist / f"{BUNDLE_NAME}.app"
    if not app.exists():
        raise FileNotFoundError(f"{app} was not produced by PyInstaller")
    dmg = dist / f"{BUNDLE_NAME}-macOS-v{__version__}.dmg"
    staging = dist / "dmg-staging"
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir()
    shutil.copytree(app, staging / app.name, symlinks=True)
    os.symlink("/Applications", staging / "Applications")
    subprocess.run(
        [
            "hdiutil", "create", "-volname", APP_NAME,
            "-srcfolder", str(staging), "-ov", "-format", "UDZO", str(dmg),
        ],
        check=True,
    )
    shutil.rmtree(staging, ignore_errors=True)
    return dmg


def rename_windows_exe(dist: Path) -> Path:
    exe = dist / BUNDLE_NAME / f"{BUNDLE_NAME}.exe"
    if not exe.exists():
        exe = dist / f"{BUNDLE_NAME}.exe"
    if not exe.exists():
        raise FileNotFoundError("PyInstaller did not produce an .exe")
    return exe


def verify_model_is_bundled() -> None:
    """Fail the build rather than ship an app that would need the network
    for a model it ships bundled.

    No LLM model weights are bundled at all anymore - removed after a
    real GitHub Releases 2 GB-per-asset limit made bundling any model a
    genuine, recurring size constraint. The user now chooses and
    downloads one themselves on first launch (app/ui/model_picker.py).
    llama_cpp (the inference ENGINE, not any model's weights) is still
    always required - see its entry in COLLECT_ALL above - since the app
    always needs it to run inference once a model is downloaded.
    """
    gliner = ROOT / "resources" / "models" / "gliner-pii" / "onnx" / "model_quint8.onnx"
    if not gliner.exists():
        raise SystemExit(
            "GLiNER weights are missing. Run: python buildtools/fetch_models.py\n"
            "The packaged app must never download them at runtime (spec section 67)."
        )
    if importlib.util.find_spec(SPACY_MODEL) is None:
        raise SystemExit(
            f"{SPACY_MODEL} is not installed in the build environment. "
            "The packaged app must never download it at runtime (spec section 67)."
        )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dmg", action="store_true", help="also build a .dmg (macOS)")
    args = parser.parse_args()

    verify_model_is_bundled()
    # The icon is generated, not committed: without this step the .ico/.icns did
    # not exist on the CI runners and the shipped app had no icon.
    subprocess.run([sys.executable, str(ROOT / "buildtools" / "make_icon.py")], check=True, cwd=ROOT)
    dist = build()

    # Prove the produced bundle is self-contained before anything ships.
    sys.path.insert(0, str(ROOT / "buildtools"))
    import verify_bundle

    problems = verify_bundle.check()
    if problems:
        for problem in problems:
            print(f"  - {problem}", flush=True)
        raise SystemExit("the build is not self-contained; refusing to publish it")

    if sys.platform == "darwin" and args.dmg:
        print("DMG:", make_dmg(dist))
    elif sys.platform.startswith("win"):
        print("EXE:", rename_windows_exe(dist))
    print("version:", __version__)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
