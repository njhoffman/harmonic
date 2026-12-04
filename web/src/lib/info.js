// Short help for legend items and metrics. `glossary` is the anchor of the full entry in docs/wiki/glossary.md.
export const INFO = {
  presence: {
    t: "Presence (1 s mean)", glossary: "presence",
    d: "The PE-A-Frame span predictor's probability that the prompted sound is playing, computed every 40 ms from the input audio (not from SAM's output) and averaged over each second.",
    w: "It is the only signal that says when a stem is absent. SAM always returns something for a prompt, so without presence a silent instrument looks like a quiet one.",
    v: [["0.0-0.1", "confidently absent"], ["0.1-0.3", "probably absent; drums cross 0.16 here"], ["0.3-0.6", "uncertain zone around the vocal and bass cutoffs (0.36)"], ["0.6-1.0", "confidently present"]],
  },
  clip: {
    t: "Clip mean", glossary: "clip-mean",
    d: "The rolling mean of the per-second presence over the clip window (default 6 s, the length of the listening clips), kept inside one job.",
    w: "It smooths single-second misses (a breath, a drum-fill gap) and shows whether a whole passage reads as present. If the 1 s line dips below the threshold but the clip mean stays above, the dip is probably a short pause.",
    v: [["far above threshold", "the passage clearly has the sound"], ["near threshold", "mixed passage; check by ear"], ["far below", "the passage clearly lacks it"]],
  },
  threshold: {
    t: "Threshold", glossary: "threshold",
    d: "The cutoff above which a second counts as accepted (sound present). Defaults are the wide-run best cutoffs: 0.36 singing voice, 0.16 drums, 0.36 bass, 0.10 man singing, 0.06 woman singing.",
    w: "Raising it trades misses for fewer false alarms. The best cutoff differs by song (0.14-0.56 for vocals), but no label-free method tested picks it better than the fixed value.",
    v: [["raise it", "fewer false alarms, more misses"], ["lower it", "fewer misses, more false alarms"]],
  },
  gate: {
    t: "Presence gate", glossary: "presence-gate",
    d: "Where the bundle's presence gate is open for this target. It opens 0.52 s before presence reaches the threshold, holds 0.52 s after it drops, and ramps over 50 ms. Only singing voice (0.36) and drums playing (0.16) are gated.",
    w: "While the gate is closed the gated target is silent and its audio moves to the gated residual, so absent-target fill-in never reaches a scene.",
    v: [["purple block", "gate open: the target passes through"], ["no block", "gate closed: target silenced"], ["short gaps", "brief closes between phrases; check that no word is cut"]],
  },
  target: {
    t: "Target RMS (dBFS)", glossary: "rms",
    d: "Loudness of SAM's target output per second, in dB relative to full scale.",
    w: "Compare with input RMS: a target close to the input level means SAM put most of the audio into the target, which on an absent prompt is fill-in.",
    v: [["within 3 dB of input", "the target holds most of the mix"], ["6-12 dB below input", "typical for a lead vocal or drums in a full mix"], ["below -60 dBFS", "effectively silent"]],
  },
  residual: {
    t: "Residual RMS (dBFS)", glossary: "residual",
    d: "Loudness of SAM's residual (everything not in the target) per second.",
    w: "Target and residual are independent estimates that approximately sum to the input. A residual far quieter than the input means the target took almost everything.",
    v: [["close to input", "the target took little"], ["much lower than input", "the target took most of the audio"]],
  },
  input: {
    t: "Input RMS (dBFS)", glossary: "rms",
    d: "Loudness of the audio SAM received for this job, per second (the mix, or the case's stem combination).",
    w: "The reference for the other levels, and a warning sign for quiet passages, where presence and separation are less reliable.",
    v: [["below -40 dBFS", "quiet passage: treat presence with care"]],
  },
  gain: {
    t: "Target gain (MUSDB18 only)", glossary: "target-gain",
    d: "Per second, how much of the expected reference stem's signal ended up in the target (projection of the target onto the reference stem).",
    w: "It measures extraction quality where the stem is present. It does not exist for absent stems or for songs without reference stems.",
    v: [["above 0.85", "good extraction"], ["0.6-0.85", "partial; listen for bleed or dropouts"], ["below 0.6", "poor; much of the stem stayed in the residual"]],
  },
  outcome: {
    t: "Decision strip", glossary: "decision",
    d: "One block per second: the presence decision at the current threshold, checked against the reference stem where one exists.",
    w: "It shows at a glance which seconds a scene would treat as present, and where that is wrong.",
    v: [["green", "accepted, stem present"], ["grey", "rejected, stem absent"], ["orange", "miss: present but rejected"], ["red", "false alarm: absent but accepted"], ["dark (no reference)", "accepted"]],
  },
  truth: {
    t: "Reference stem present", glossary: "reference-stem",
    d: "The MUSDB18 label: the stem is in this case's input and its level is within 40 dB of the track's loudest stem second.",
    w: "This is the ground truth for misses and false alarms. A very quiet but audible part can fall below -40 dB and count as absent.",
    v: [["dark block", "present by label"], ["no block", "absent by label"]],
  },
  context: {
    t: "Context window", glossary: "context-window",
    d: "How much audio SAM sees per job. 20 s is one job over the core; 10 s is two 10 s jobs (ctx10a, ctx10b) over the same core; 30 s adds 5 s on each side.",
    w: "SAM separates each job independently; context can stabilize a prompt or confuse it. On MUSDB18, 10 s was best for singing voice on 13 of 16 tracks, but on full songs shorter chunks mean more seams.",
    v: [["10s", "most seams, best MUSDB gain for vocals and drums"], ["20s", "current full-song default"], ["30s", "never better on MUSDB gain; most consistent across Billie Jean seams"]],
  },
  composite: {
    t: "Composite score", glossary: "composite-score",
    d: "The mean of four parts, each 0-1 with higher better: expected-stem gain, 1 - leakage of other stems, presence balanced accuracy at the current threshold, and 1 - absent fill-in.",
    w: "A single number to order the rows. Read the parts before choosing: a prompt can rank high on gain and still fail on absent fill-in.",
    v: [["> 0.8", "strong overall"], ["0.6-0.8", "usable with caveats"], ["< 0.6", "weak"]],
  },
  disagree: {
    t: "Overlap disagreement", glossary: "overlap-disagreement",
    d: "In each chunk overlap, two neighbouring jobs separated the same audio. The value is the difference in the share of the band's energy each put in its target (bass 30-150 Hz, vocal 500-4000 Hz).",
    w: "It measures chunk-to-chunk instability without reference stems: the audible steps where bleed changes at a seam.",
    v: [["< 0.10", "consistent"], ["0.10-0.25", "audible on attentive listening"], ["> 0.25", "a clear step at that seam"]],
  },
};
