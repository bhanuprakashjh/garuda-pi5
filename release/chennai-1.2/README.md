# Chennai bench kit 1.2

Built locally, **not published**. The [published kit is 1.1](../chennai-1.1/README.md), and its general instructions still apply. [What changed](RELEASE.md).

Build and check it from a clean checkout, with the published 1.1 ZIP for the unchanged Desktop part:

```sh
python3 release/chennai-1.2/build.py build OUT_DIR --desktop GARUDA-Chennai-Bench-1.1.zip
python3 release/chennai-1.2/build.py check OUT_DIR/GARUDA-Chennai-Bench-1.2.zip --desktop GARUDA-Chennai-Bench-1.1.zip
python3 -m pytest tests/release/test_chennai_kit.py bench/test_pi_load.py
```

`Pi-bench-guide.pdf` is BENCH.html printed with Chrome. Print it again after changing that page:

```sh
google-chrome --headless=new --no-pdf-header-footer --print-to-pdf=Pi-bench-guide.pdf BENCH.html
```

To check 1.1 use its own tag. Its check compares with the source files of that release, which have changed since.
