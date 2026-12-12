# -*- mode: python ; coding: utf-8 -*-
# PyInstaller build file. Run from the repository root:
#   pyinstaller packaging/instructional_assistant.spec
#
# The build is a folder (dist\InstructionalAssistant\) holding InstructionalAssistant.exe.
# It includes the window, the profiles, local speech-to-text (faster-whisper), and
# document search. It does not include API keys, speech or embedding models (they
# download on first use into the user's profile), or the optional Kokoro voice.
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

datas = [('../profiles', 'profiles'), ('../ui', 'ui')]
datas += collect_data_files('faster_whisper')   # Silero voice-activity model
datas += collect_data_files('fastembed')
datas += collect_data_files('webview')

hiddenimports = collect_submodules('webview') + ['clr', 'keyring.backends.Windows']

a = Analysis(
    ['../run_assistant.py'],
    pathex=['..'],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['kokoro_onnx', 'phonemizer', 'tkinter', 'pytest'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='InstructionalAssistant',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='InstructionalAssistant',
)
