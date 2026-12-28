# A/B test toolkit

Plan a test, read the result, and avoid the two mistakes that ruin most tests: too few people and checking too early.

![Sample size and early checking](output/ab_test_lessons.png)

## Run it

```bash
pip install -r requirements.txt
python abtest.py size --base 0.10 --lift 0.02          # how many people do I need?
python abtest.py compare --a 500 5000 --b 580 5000     # did B win?
python abtest.py charts
python -m pytest
```

```text
3,841 people in each group
A 10.00%, B 11.60%. Difference +1.60 points, 95% range +0.38 to +2.82, p = 0.010
```

**How to read it:** B did better by 1.6 points. The true gain is likely between 0.4 and 2.8 points, so it is probably real but its size is uncertain.

## What it teaches

- **Small gains need big tests.** Finding a 1-point gain takes 14,751 people per group. A 5-point gain takes 686.
- **Do not stop early.** With no real difference at all, checking 10 times and stopping at the first "significant" result is wrong about 19% of the time, not 5%.
- **Check the split first.** If a 50/50 test ends up clearly uneven, the setup is broken and the result cannot be trusted. The tool warns you.

## The method

$$n = \left(\frac{z_{\alpha/2}\sqrt{2\bar p(1-\bar p)} + z_{\beta}\sqrt{p_1(1-p_1)+p_2(1-p_2)}}{p_2-p_1}\right)^2$$

This is the standard size for comparing two rates, with 5% false alarms and 80% power.

## Does it work?

- The p-value is checked against SciPy's chi-squared test.
- 4,000 simulated tests confirm that the suggested size really finds the effect about 80% of the time.

## Limits

- Only for yes/no results such as sign-ups or purchases, with one comparison at a time.
- With very few conversions, use an exact test instead.
