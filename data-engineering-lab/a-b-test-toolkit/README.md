# A/B test toolkit

**Question:** Did the change really work, and is that enough to act on?

**Answer:** Often the arithmetic is right and the way of reading it is wrong. On simulated tests where nothing had changed,
three common shortcuts reported a win or loss 19% to 39% of the time instead of 5%. The corrected versions here stay close to 5%.

![False alarms by method, and how small tests overstate gains](output/study.png)

## Findings

Each row comes from at least 4,000 simulated tests where the truth is known ([all numbers](output/study.csv)).

| Situation | Usual shortcut | Corrected | What the correction costs |
|---|---|---|---|
| Check 10 times, stop at the first win | 19% false alarms | 4.7% | Chance of finding a real gain falls from 81% to 79%. In return, tests end with 23% fewer people on average |
| Look at 10 metrics | 39% have a false alarm | 4.9% | Each single metric needs stronger evidence |
| Count visits when people return | 19% false alarms | 5.3% | None. The shortcut was simply overconfident |
| Noisy metric such as spending | 42% chance of finding a 10% gain | 63% | Needs each user's spending from before the test |

Three things that are easy to miss:

- **Winning small tests exaggerate.** With only a 9% chance of finding a real gain, the tests that did win reported 3.9 times
  the true size. At the usual 80%, they still overstate it by 13%. Expect a shipped change to do less than its test said.
- **The noise-reduction method can destroy a result.** It removes what earlier behaviour explains. When the "before" number
  was really measured after the change went live, it reported only 36% of the true gain.
- **Significant is not the same as worth doing.** `compare` asks for the smallest gain that would repay the work and gives a
  decision, not just a p-value.

## Run it

```bash
pip install -r requirements.txt
python abtest.py size --base 0.10 --lift 0.02 --looks 5
python abtest.py compare --a 500 5000 --b 580 5000 --worthwhile 0.01
python study.py          # repeats the study above in seconds
python -m pytest
```

```text
3,841 people in each group
Stop early only if the p-value is below the limit for that look:
  look 1:      769 per group   p < 0.000001
  look 2:    1,537 per group   p < 0.000788
  look 3:    2,305 per group   p < 0.007357
  look 4:    3,073 per group   p < 0.022020
  look 5:    3,841 per group   p < 0.042202

A 10.00%, B 11.60%. Difference +1.60 points, 95% range +0.38 to +2.82, p = 0.010
LIKELY GAIN, SIZE UNCERTAIN: B is better, but maybe by less than you need
```

If the split between groups is too uneven to be chance, `compare` refuses to give a decision, because something in the setup
is broken.

## Which tool for which problem

| Problem | Use |
|---|---|
| Yes/no result, one look | `abtest.compare` |
| You want to stop early | `abtest.py size --looks N`, limits from `sequential.limits` |
| Orders per visit, clicks per view | `metrics.ratio_test`, one total per user |
| Noisy metric, earlier behaviour known | `metrics.cuped` |
| Several metrics | Name one main metric before the test. Use `metrics.holm` for the rest |
| Uneven split, planned or not | `metrics.split_p_value` |

## How it is checked

- P-values match SciPy's chi-squared test. The error for ratio metrics matches a bootstrap.
- The early-stopping limits match the output printed by the
  [University of Wisconsin's Lan-DeMets program](https://biostat.wisc.edu/?p=1085): 4.877, 3.357, 2.680, 2.290 and 2.031.
- The tests rerun a smaller version of the study and fail if a corrected method drifts from 5%.

## Methods

- Early stopping: O'Brien and Fleming (1979), [Biometrics 35:549](https://doi.org/10.2307/2530245). Lan and DeMets (1983), Biometrika 70:659.
- Range for two rates: Newcombe (1998), Statistics in Medicine 17:873, method 10.
- Noise reduction (CUPED): Deng, Xu, Kohavi and Walker (2013), [WSDM](https://exp-platform.com/cuped/).
- Ratio metrics: Deng, Knoblich and Lu (2018), [Applying the delta method in metric analytics](https://arxiv.org/abs/1803.06336v2).

## Limits

- All data is simulated. The size of each problem depends on how often users return and how well the past predicts the
  future, which were chosen to be plausible, not taken from a real product.
- The looks must be planned as shares of a fixed total. Extending a test after a disappointing result breaks the guarantee.
- It assumes users do not affect each other. Marketplaces and social features need a different design.
- The gain measured when a test stops early is overstated too. The toolkit does not correct for that.
