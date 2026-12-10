# Normobaric Hypoxia Training Budget Calculator

Estimate compressed air, nitrogen and oxygen for a training program in free-gas cubic metres (m³) and Colombian pesos (COP). Value the gas consumed, determine how many complete student-sessions the available stock supports, or calculate the additional whole refills needed at supplier prices.

## Run the calculator

Python 3.8 or later and its standard library are sufficient.

```sh
git clone https://github.com/strikerdlm/BudgetNormobaricHypox.git
cd BudgetNormobaricHypox
python NormobaricHypoxia_Cost.py
```

Menu options 1–4 retain the original modeled workflow. Option 4 reuses one altitude and set of phase durations throughout. Option 6 accepts measured gas draw or the budget model, usable opening stock and optional supplier refill quotes. Press Enter to accept a displayed default. Each student exposure counts as one session.

## Demand and pricing assumptions

- **Measured demand.** Enter air, nitrogen and oxygen in m³ per complete student-session. For a group meter reading, divide each gas total by the number of completed student-sessions. Use a common free-gas reference condition for metered draw, usable stock, refill size and volumetric price. Metered use may capture equipment purge, leaks or idle consumption when the measurement includes them.
- **Historical demand model.** Convert simulated feet to metres with 0.3048. Assumed flow in L/min is `min(60, 6 × (1 + max(0, metres − 1500) / 1000))`. Multiply flow by exposure minutes and divide by 1000 for air. Budget an additional 5% of that air volume as nitrogen. Multiply the same flow by separate recovery minutes and divide by 1000 for oxygen. This fixed allowance gives no delivered FiO₂, target mixture or device setting. The model does not account for Bogotá site pressure or equipment losses.
- **Capacity.** For each gas with positive draw, divide usable opening m³ by m³/session and round down. The smallest count limits the total. All gases tied at that whole-session count are reported. A gas with zero draw imposes no constraint. A required gas with zero stock gives zero capacity.
- **Consumption valuation.** Multiply each gas volume by its COP/m³ rate and sum. The included prices are historical examples. Enter the contingency as a fraction, e.g. `0.10` for 10%. It changes the monetary budget only.
- **Purchasing.** Subtract usable opening stock from total program demand for each gas. Divide any positive shortfall by usable m³ per refill and round **up**. Multiply by the supplier's COP per whole refill. Unused gas carries between sessions and weeks. Enter zero stock for purchases from empty. The displayed stock defaults assume one full cylinder of each gas. Consumption value and purchasing cost are separate views of the same program. Do not add the two totals.

### Reference program

The defaults are 20 student-sessions per week for 26 weeks, 25,000 simulated ft, 20 exposure minutes and 5 additional recovery minutes. Assumed flow is 42.72 L/min.

| Gas | COP/m³ | m³/session | m³/week | m³ for 520 sessions | Usable stock for capacity (m³) | Whole sessions from stock |
|---|---:|---:|---:|---:|---:|---:|
| Air | 17,853 | 0.8544 | 17.088 | 444.288 | 10 | 11 |
| Nitrogen | 17,838 | 0.04272 | 0.8544 | 22.2144 | 9 | 210 |
| Oxygen | 19,654 | 0.2136 | 4.272 | 111.072 | 10 | 46 |

Air limits this inventory to **11 complete student-sessions**. Program gas consumption costs **COP 10,511,143.22**, or **COP 11,562,257.54** with the 10% allowance. If the program starts from empty and usable refill sizes are 10, 9 and 10 m³, respectively, it requires 45 air, 3 nitrogen and 12 oxygen refills. A purchasing total requires actual refill prices.

### Measured purchasing example

For 24 student-sessions at 0.30, 0.02 and 0.15 m³ of air, nitrogen and oxygen per session, opening stocks of 1.8, 0.5 and 1.0 m³ support **6 sessions**, jointly limited by air and oxygen. With refill sizes of 2, 1 and 1 m³, buy **3 air, 0 nitrogen and 3 oxygen refills**. At example refill prices of COP 100,000, 80,000 and 90,000, additional expenditure is **COP 570,000**, or **COP 627,000** including a 10% allowance.

## Calculation corrections and API compatibility

The previous implementation returned 2 sessions for 0.30 m³ of stock at 0.10 m³/session because it truncated a binary floating-point quotient. The corrected result is 3. Exact ratios derived from decimal inputs also preserve a real shortfall immediately below a whole-session boundary. Zero recovery previously caused a division by zero in the capacity calculation. The oxygen-specific result is now `None` for zero draw, and the remaining gases determine the limit.

At sea-level room-air defaults, the previous implementation returned PaO₂ 144.37 mmHg and SaO₂ 47.14%. It subtracted 5 mmHg directly from humidified inspired PO₂, omitting the CO₂ and respiratory quotient term required to estimate alveolar PO₂. It then applied a saturation curve with 50% saturation at 150 mmHg. Budget inputs alone do not establish a trainee’s PaO₂, SaO₂ or heart rate. The calculator has retired those predictions. [Alveolar gas equation](https://pubmed.ncbi.nlm.nih.gov/29489223/) · [Arterial blood gas reference values](https://medlineplus.gov/ency/article/003855.htm)

`calculate_gas_consumption` and `calculate_student_capacity` retain their positional arguments, existing output keys and units. For new callers, use `calculate_planning_parameters` for modeled altitude and budget flow. The legacy `calculate_physiological_parameters` function keeps the three retired output keys with values of `None`. The pressure field is the reference pressure at simulated altitude. The ambient pressure in a normobaric facility is a separate measurement. Reference pressure is available through 11,000 m, the upper boundary of the implemented tropospheric formula. Above that, pressure is `None` and the budget model still runs. [NASA atmosphere model](https://www1.grc.nasa.gov/beginners-guide-to-aeronautics/earth-atmosphere-equation-metric/)

For measured data, pass dictionaries keyed by `air`, `nitrogen` and `oxygen` to `consumption_from_draw`, `capacity_from_draw` and `calculate_refill_budget`. Decimal strings preserve the original metering precision. All-zero draw has no finite capacity and is rejected.

## Regression tests

```sh
python -m unittest discover -s tests -v
```

## Author

Diego Malpica
