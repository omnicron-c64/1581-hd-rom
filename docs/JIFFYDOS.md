# HD support for a JiffyDOS 1581 ROM

`tools/patch_jiffydos.py` adds the HD support to **your own** JiffyDOS 6.01
ROM for the 1581. No JiffyDOS code is in this project, and a patched ROM must
not be passed on: it contains JiffyDOS.

```text
python -m pip install -r requirements.txt
python tools/patch_jiffydos.py JiffyDOS_1581.bin JiffyDOS_1581-HD.bin
```

The input is 32,768 bytes with SHA-256
`ed5fd5b75b204c7134b6294584b80cd2b68611393549f68d0b21c5b9d1818525`. Another
version gives a warning, and is refused if the bytes to be changed are not the
expected ones.

`--ips build/jiffydos-1581-hd.ips` writes the changes as an IPS patch instead,
for people without Python. Releases have it as
`JIFFYDOS-1581-6.01-HD.ips`. It holds only this project's code. An IPS program
does not check the ROM, so compare the SHA-256 first.

## How it works

JiffyDOS changes only some 1,200 bytes of revision 02. The HD code is
assembled so that no stock routine moves. It goes to `$E446`, behind the
JiffyDOS code, and the calls to the wrapped routines are redirected there.
JiffyDOS checks a ROM checksum at power-on, which stock revision 02 skips; the
byte at `$FEFE` keeps the sum unchanged.

Mode selection is as in the plain HD ROM: `U0>H` and `U0>D`.

## Status

Tested in an emulated 1581 only: HD and DD directories, load, save, reset and
a full HD format. No physical 1581 validation yet. With the emulated drive on
a real C64 a 10.7 KB program loads in about 4.3 seconds, with the plain HD ROM
and the normal KERNAL in 23.5 seconds.
