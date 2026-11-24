# DECtalk for Bread OS

`tts-dectalk` is the DECtalkMini English speech engine for Bread OS readers,
packaged for the Openbread feeds. It depends on `bread-speech-runtime`
(>= 0.6-3) and registers `dectalk` / DECtalk on every supported firmware. NLS
eReader firmware discovers changes immediately; Braille Reader firmware needs a
reboot. Select the voice in Settings > Speech > Voice.

This repository holds the provider, a small adapter between the speech runtime
and the engine. The engine is
[dectalk/DECtalkMini](https://github.com/dectalk/DECtalkMini), branch
`dectalk-develop`, pinned by commit in the Openbread recipe
(`packages/tts-dectalk/package.yaml`) and built unmodified. It has its US
dictionary built in and nine voices: Paul, Betty, Harry, Frank, Dennis, Kit,
Ursula, Rita and Wendy. Output is 11025 Hz, signed 16-bit mono PCM.

## Provider protocol

```text
provider voices
provider synthesize VOICE_ID WORDS_PER_MINUTE
```

`voices` prints lowercase IDs and names, tab separated. `synthesize` reads UTF-8
text from stdin and writes a complete WAV to stdout. It accepts rates 80..450.
Input is limited to 64 KiB and buffered PCM to 16 MiB; errors produce no
partial WAV and diagnostics go to stderr. The program does not open audio
hardware, start children, change its process group or load dictionaries or
configuration files. Default signal handling lets the audio worker cancel it.

The engine reads a single-byte character set. The provider validates UTF-8,
maps Latin-1 and Windows punctuation, and replaces other characters with
spaces. Brackets become parentheses, so plain text cannot enter DECtalk command
or phoneme mode.

The engine starts Paul asynchronously. The provider sends the rate through the
engine first, then selects the voice. In the other order every voice falls back
to Paul; the tests catch that.

## Build and test

On Linux or WSL with Debian GCC 14 and `arm-linux-gnueabihf-gcc`:

```sh
sh build.sh /path/to/DECtalkMini      # writes dist/
python3 test_provider.py
```

The build makes a host executable for the tests and a static Cortex-A5/VFPv3-D16
hard-float ARM executable with no library dependencies. `PROVIDER_DIR` names
another output directory. Set `QEMU_ARM` (for example `qemu-arm`) to run the
ARM tests too. The build fixes the source timestamp, seeds, path mapping and
build ID, so the same toolchain gives the same bytes.

## Licenses

The engine has no repository-wide license. Its sources keep proprietary and
restricted-rights notices from Fonix, Force Computers, SMART and Digital
Equipment Corporation. The main DECtalk repository also has a proprietary
[LICENCE](https://github.com/dectalk/dectalk/blob/develop/LICENCE). Public
source does not grant redistribution rights, and nothing in this repository
changes the rights attached to the engine. `UPSTREAM-NOTICES.txt` keeps the
copyright-bearing leading comment of each source file; `upstream.json` records
where the engine came from. Whether the package may be distributed is for the
publisher to settle.

The provider is a static ARM program, so it carries Debian glibc and libgcc
runtime code. Their notices and license texts are in `licenses/`.
