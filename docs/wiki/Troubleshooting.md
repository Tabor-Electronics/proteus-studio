# Hardware notes and troubleshooting

## Instrument errors

Proteus Studio clears the error queue before each download and checks after every command,
so a failure names the command: *"the instrument rejected :SOUR:INT NONE: …"*.

| Error | Seen when | What to do |
|---|---|---|
| **205, invalid data type** / "unfinished operation" | data in the wrong sample size (8-bit sent to a 16-bit model) | Fixed: the AFG picks the size by model. Report it if it comes back. |
| **208, syntax error** | a command the instrument doesn't know. `:INST:SEL` from the older command table caused this. | Fixed: channels are selected with `:INST:CHAN`. |
| **11, Resource temporarily unavailable** | even `:INST:CHAN 1` refused; the instrument was stuck, likely after a capture was cut off mid-transfer | The AFG retries once. If `:SYST:ERR?` keeps returning it, close the app (and WDS), **power-cycle the instrument** and reconnect. |
| **VI_ERROR_TMO** (timeout) | the instrument didn't answer within 10 s, often a capture that never returned data | The window stays usable; the status line shows the error. Press **Single** again; if it repeats, check `:SYST:ERR?` and power-cycle. |

## Behaviour confirmed on a P9484M (firmware 1.240.36, LAN)

- Direct mode at **9 GS/s plays 16-bit samples** cleanly; 8-bit data is refused or garbled.
- **Direct mode doesn't reset interpolation**: after DUC use `:SOUR:INT?` still reads X8 and a
  direct waveform plays at 1/8 of `:FREQ:RAST`. The AFG sends `:SOUR:INT NONE`.
- `:SYST:INF:DAC?` answered **M0** once and **M1** later, depending on the instrument's state.
  So the sample size is not taken from it for known models.
- A 1 GHz CW and a 16QAM at 2.2 GHz were measured correctly through the DDC.

The [proteus-driver hardware notes](https://tabor-electronics.github.io/proteus-driver/wds-notes/) keep the full list of what is still to be checked on hardware,
including the 8-bit P908x models.

## Common questions

**The scope shows a comb of lines instead of my tone.** Check that interpolation is off on that
channel (`:SOUR:INT?` should not be X8 in direct mode); playing from the AFG again sets it.

**The VSA says the signal is too wide.** The DDC's IQ rate is 140.6 MS/s, so roughly 125 MHz of
bandwidth. Lower the symbol rate; the message gives the largest that fits.

**The VSA says the capture holds too few symbols.** Raise the record length, or press **Run**
again: in digital mode it lengthens the record itself.

**Nothing found on the LAN.** The PC and instrument must be on the same subnet. With a direct
cable both use 169.254.x.x addresses, and the full sweep can take up to a minute. You can
always type the IP.

**The app crashed with "QThread: Destroyed while thread is still running".** Fixed: captures that
are still running when stopped are left to finish. If you see it again, copy the last lines of
the Anaconda Prompt window.

**My commits show the wrong GitHub name.** Set this repo's identity with
`git config user.name` and `git config user.email` before committing.
