# Promotion Lift Experiment - Readout

**Question.** Does the promotion increase revenue, and does it steal sales from
nearby stores?

**Design.** 50 matched pairs of stores (treatment vs control),
8 pre-period weeks and 8 test weeks.
A separate set of 20 nearby stores and
20 far controls measures spillover without
contaminating the primary comparison.

## Headline result

| Metric | Value |
|---|---|
| Direct lift | +8.20% |
| 95% confidence interval | +6.92% to +9.48% |
| p-value (paired t-test) | <0.0001 |
| p-value (Welch robustness check) | <0.0001 |
| Incremental revenue, test period | $84,649 |
| 95% bootstrap interval | $69,801 to $100,395 |

## Where the lift is strongest

```
region store_format  pairs lift_pct avg_incremental_weekly_revenue
 North        Urban      2   +12.9%                        $22,670
 South        Urban      4   +11.8%                        $11,827
 North       Outlet      3   +10.0%                         $8,718
  East     Suburban      5    +9.4%                         $9,554
 North     Suburban      3    +8.4%                         $9,694
  West       Outlet      9    +8.2%                        $13,032
  East        Urban      7    +7.9%                         $8,847
  West        Urban      5    +7.2%                         $8,233
  East       Outlet      2    +6.6%                         $7,330
 South     Suburban      4    +6.5%                        $14,532
  West     Suburban      3    +5.5%                         $7,032
 South       Outlet      3    +4.8%                         $6,381
```

## Cannibalization

| Group | Stores | Average change |
|---|---|---|
| Nearby spillover stores | 20 | -1.06% |
| Far control stores | 20 | +1.59% |
| Difference (cannibalization) | | -2.65% |

95% CI for the difference: -4.37%
to -0.92%
(p = 0.0035).

Net lift in dense trade areas: **+5.56%**.

## Recommendation

Roll out by density. The direct lift is statistically significant and remains positive after allowing for nearby-store cannibalization. Start with urban formats in North and South, where lift is 11-13%, and hold outlets for a second wave.

## Caveats

- Data is simulated; the design and inference are real, the numbers are not.
- The timeline is the progress proxy elsewhere in this project; here the
  experiment has a clean pre/post split, so no proxy is needed.
- Eight weeks may not capture seasonality beyond the test window. A holdout
  through a full quarter would be the production next step.
