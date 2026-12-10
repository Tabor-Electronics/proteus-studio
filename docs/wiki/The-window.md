# The window

```
┌ header: logo · [Direct · AFG + Scope][IQ · VSG + VSA][Tools] · Transport · Find on LAN · Connect ┐
├ Instrument now: CH1 Direct · sine 100 MHz · 2.5 GS/s · 16-bit   RX Real · Scope running   Layout ▾ ┤
│                                                                                                  │
│      TX panel (blue heading, ◂ Hide TX)        │        RX panel (green heading)                 │
│                                                                                                  │
├ AI · Direct  [ Ask AI about this view, or describe a signal to play… ]                  [Ask AI] ┤
└ status bar: instrument identity                                                                  ┘
```

## Views

| Button | Shows |
|---|---|
| **Direct · AFG + Scope** | TX: AFG beside RX: Scope |
| **IQ · VSG + VSA** | TX: VSG beside RX: VSA |
| **Tools** | TX: Channel, AI assistant, SCPI console |

Switching away from a view stops its scope or VSA, because the two RX panels share the
digitizer.

## Instrument now

One chip per TX channel that Proteus Studio has set up, then the RX side, for example:

- `CH1 Direct · sine 1 GHz · 9 GS/s · 16-bit`
- `CH2 IQ · 16QAM · 1.2 GHz · X8`
- `RX DDC · VSA running`

It reflects what Proteus Studio itself sent. Commands typed in the SCPI console are not
tracked.

## Layout

| Layout | Use |
|---|---|
| **Side by side** | Wide screens. In the IQ view the settings columns narrow (labels above fields, buttons stacked) so the four displays get the room. |
| **TX above RX** | Tall screens |
| **One at a time** | TX and RX as two tabs within the view. The default on screens narrower than 1600 px. |

## Hide TX

**◂ Hide TX** on the TX heading folds the TX panel to one line:

`TX  TX1 · 16QAM · 20 MS/s · 1.2 GHz · DAC 9 GS/s X8 · + noise 25 dB SNR   — last status   [Play] [Show TX ▸]`

The RX displays take the whole width. **Play** downloads and plays the settings shown;
**Show TX ▸** brings the panel back. The AI still sees the folded TX settings.

## Tools

- **TX: Channel**: sample clock, amplitude, offset and output for one channel. It reads the
  channel back from the instrument when shown, on **Read from instrument**, and after the AI
  plays something.
- **AI assistant**: the full conversation, provider choice (Claude or Gemini), **Show SCPI**
  and **Dry run**. See [AI assistant](AI-assistant.md).
- **SCPI console**: type any SCPI command or WDS command key and see the reply.

## Ask AI bar

Always at the bottom. Its label shows the current view (**AI · Direct**, **AI · IQ**). Your
question goes with the current view's settings for both panels, so *"is my frequency exact?"*
or *"make it 64QAM"* needs no extra explanation.
