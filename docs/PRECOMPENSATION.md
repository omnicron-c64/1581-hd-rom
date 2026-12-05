# WD177x write-precompensation selection

## Finding and credit

Jim Drew's report, supplied by the project owner, prompted this investigation.
The stock 318045-02 binary and the first HD alpha contain a selection policy
that contradicts Western Digital's documented active-low command flag.

This project independently checked the stock binary and exercised its 6502
routine. It has not measured write-data transitions on real WD silicon and
does not claim to have reproduced the reported disk-reliability consequences.

## Manufacturer documentation

Western Digital's WD177X-00 family application notes, printed page 1-25, state
that clearing bit 1 of a Write command enables precompensation. That note
specifies a nominal 125 ns shift. The WD1772-02 application notes, printed page
1-51, also specify active-low enable, but give a nominal 187 ns shift.

- [WD177X-00 application notes, PDF page 25 / printed page 1-25](https://colorcomputerarchive.com/repo/Documents/Manuals/Hardware/Western%20Digital%20Floppy%20Controller%20-%20WD177X.pdf#page=25)
- [Western Digital handbook, WD1772-02 application notes, printed page 1-51](https://www.tiffe.de/Robotron/misc/Winchester-HD/Western_Digital/western_Digital.pdf#page=76)

The command flag selects the chip's precompensation circuit; the ROM does not
program a shift duration. Treating all WD1772 revisions as 125 ns is therefore
incorrect. Actual timing and the most suitable policy for the FZ-357A remain
hardware-validation questions.

## Stock revision-02 behavior

The verified stock binary starts `precmp` at `$CFE3`. It subtracts `pstartsec`
at `$94` from the physical cylinder, compares the wrapped result with 43, and
sets bit 1 for values at or above 43. With the usual `pstartsec=1`:

| Physical cylinder | P bit | Write Sector | Write Track | Documented precomp state |
|---|---:|---|---|---|
| 0 | 1 | `$AA` | `$FA` | Disabled |
| 1-43 | 0 | `$A8` | `$F8` | Enabled |
| 44-79 | 1 | `$AA` | `$FA` | Disabled |

These bytes are the policy output when the command templates initially contain
`$AA` and `$FA`; this table is a CPU trace, not a physical logic-analyzer trace.
Cylinder 0 wraps to `$FF` during subtraction. The subsequent CMP replaces the
subtraction carry, so that cylinder takes the same branch as the inner tracks.

The correct stock branch addresses are `$CFE8 BCC $CFFC`, `$CFFA BCS $D00C`,
and `$D00C RTS`. These differ from the addresses in the quoted initial listing
but do not change its interpretation.

## Corrected alpha.2 policy

`firmware/precomp.src` uses the zero-based physical cylinder directly:

| Physical cylinder | P bit | Write Sector | Write Track | Documented precomp state |
|---|---:|---|---|---|
| 0-43 | 1 | `$AA` | `$FA` | Disabled |
| 44-79 | 0 | `$A8` | `$F8` | Enabled |

The change retains the stock routine's effective cylinder-44 boundary for
normal sector numbering, reverses the polarity to match WD's documentation,
and removes the irrelevant sector-ID subtraction. It does not claim that
cylinder 44 is an experimentally determined optimum for this mechanism/media.

The shared entry point covers DD cached writes, HD sector writes, and streaming
formatting. Both stock reference ROMs and their exact-rebuild checks remain
unchanged. The archived routine is retained as `precmp_dd` for comparison;
despite that internal name it is not the DD-mode entry point. Both density
modes use the corrected `precmp` entry.

Six new regressions cover the stock bug, every cylinder in both density modes,
multiple first-sector IDs and prior flag states, preservation of unrelated
bits, and the command bytes emitted by all three write paths. They validate
software command selection, not the analog action of precompensation.

The published `v0.1.0-alpha.1` assets are unchanged and still contain the stock
selection bug. This correction is included in `v0.1.0-alpha.2`. Existing
disk recordings are not changed by reading them or installing the fix; only
subsequent writes use the corrected policy.
