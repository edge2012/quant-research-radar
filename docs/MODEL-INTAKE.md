# Model intake procedure

## Why

We take in each third-party model for a purpose drawn from the authors’ stated uses. Most disagreements about whether a model works begin when people test different claimed uses.

## Step 1 — Scope summary (before any measurement)

**Purpose** — Begin every intake by documenting exactly what the authors claim.  
**Output** — A one-page scope summary covering the eight items below.  
**Failure mode** — Local results or the reviewer’s judgment change how the original claims are described.

Use only primary sources from the authors (paper, repository README, official demo or model card). Tag every claim with its source and exact location in brackets. Exclude local results and judgments.

- [ ] State the model’s positioning in one line in the authors’ own words.
- [ ] Describe how the input is represented.
- [ ] Identify what one prediction returns (point, path or distribution).
- [ ] List every claimed use and the evidence the authors gave for each.
- [ ] Record what the authors do not claim.
- [ ] Identify disagreements between sources.
- [ ] List what users must supply themselves.
- [ ] Include verbatim excerpts with locations.

## Step 2 — Choose one claimed use

**Purpose** — Pick the claimed use whose output the product would actually consume.  
**Output** — A use specification naming the product decision, frequency, horizon and cost implied by that use.  
**Failure mode** — A result for one use leads to accepting or rejecting the model as a whole.

## Step 3 — Measure at that use’s own operating point

**Purpose** — Measure the quantity that matters to the product at the frequency and horizon fixed in step 2.  
**Output** — A comparison of that quantity for the model and competing baselines on the same held-out sample.  
**Failure mode** — A mismatched baseline, horizon or sample makes the comparison misleading.

Split the sample at the authors’ pre-training cutoff. Reserve observations strictly after the cutoff for out-of-sample testing and exclude them from fitting and tuning. If the cutoff is unknown, flag the split as unverified.

## Step 4 — Decide on the money

**Purpose** — Decide which option produces the best net financial outcome for this use.  
**Output** — One table comparing outcomes over the same period in the same currency, with one row per alternative.  
**Failure mode** — Statistical diagnostics alone drive the decision.

| Option | Gross outcome | Costs | Net outcome (gross less costs) |
|---|---:|---:|---:|
| Use the model | | | |
| Competing alternative | | | |
| Do without the model | | | |

## Step 5 — Only then tune

**Purpose** — After the financial decision, target the quantity measured in step 3 when fine-tuning or changing features.  
**Output** — A comparison with the untuned version on that quantity using fresh held-out data.  
**Failure mode** — Tuning improves the paper’s metric while leaving the product outcome unchanged.
