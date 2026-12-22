"""Entry point for the packaged LithoLog Studio (PyInstaller) and for `python litholog_studio_entry.py`."""
import sys


def self_check() -> int:
    """Write a PASS/FAIL report and exit; used to test a fresh build."""
    from litholog.studio.app import _note
    from litholog.studio.graphics import prepare

    args = sys.argv[1:]
    code = prepare(args, _note, script=[__file__])       # may start a second copy with software graphics
    if code is not None:
        return code
    i = args.index("--self-check")
    report = args[i + 1] if len(args) > i + 1 else "litholog_check.txt"
    try:
        # After a crash, or after 200 s without an end, <report>.trace says where every thread stood.
        import faulthandler
        trace = open(report + ".trace", "w")
        faulthandler.enable(file=trace)
        faulthandler.dump_traceback_later(200, file=trace)
    except Exception:  # noqa: BLE001 - diagnostics only
        pass
    try:
        from litholog.studio.smoke import check
        return check(report)
    except BaseException:  # start-up/import failure: write it down instead of a hidden error dialog
        import traceback
        from pathlib import Path
        Path(report).write_text("LithoLog Studio Self-Check Report\n" + "=" * 40 + "\nFAIL: start-up error\n"
                                + traceback.format_exc() + "\nRESULT: FAIL\n", encoding="utf-8")
        return 1


if __name__ == "__main__":
    if "--self-check" in sys.argv:
        raise SystemExit(self_check())
    from litholog.studio.app import main
    raise SystemExit(main())
