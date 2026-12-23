# Live proofs

## 1. Ping through Google Meet in Chrome
Self-check, no call: ping arrives on Slipring Mic at 1980 Hz, peak 0.70.

| Noise cancellation | Silent, heard of 5 | Talking, heard of 5 |
|---|---|---|
| On | 0 (original ping) | not counted separately |
| Off | came through (exact count not given) | not counted separately |

Pass: at least 9 of 10 with it on.

Finding: voice came through, ping did not, until noise cancellation was turned off. Meet's filter removes the original ping.
Next: three reshaped pings, `tools/ping_lab.py`.

### Reshaped sounds, noise cancellation on
| Sound | Result on the phone |
|---|---|
| A low bell | Not heard, or extremely quiet |
| B sung chime | Heard fine, now `arrive()` |
| C spoken ching | Heard fine, now `vanish()` |

Exact counts, and quiet versus talking, were not reported. Final confirmation: 10 of 10 heard while talking, noise cancellation on. **PASS.**

## 2. Virtual camera in Google Meet
`/dev/video42` "OBSBOT Virtual Camera" and `/dev/video43` "Slipring" both listed. Meet shows the test card from Slipring. **PASS.**
Seen in the computer's own preview; smoothness on a second device not reported, covered again by the Task 8 soak.
