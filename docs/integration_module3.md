# Module 3 – Integration Guide

This document explains how other team members should integrate with my work (Module 3 – Linear Programming).

## 1. My Module

Main file:

```text
models/module3_pl.py
```

Main function:

```python
result = solve_module3_pl(data, config)
```

Inputs:
- `HospitalData`
- `ScenarioConfig`

Output:
- `Module3Result`

## 2. What Other Members Must Know

### Member 1 – Architecture and Pipeline

- Use the official `HospitalData`, `ScenarioConfig` and `Module3Result` from `core/schemas.py`.
- Import my function from `models.module3_pl`.
- Execute Module 3 first in `core/pipeline.py`.
- Pass its results to Modules 1 and 2.
- Do not create another version of my result class.

Example:

```python
m3_result = solve_module3_pl(data, config)
```

### Member 3 – Module 1 (PLNE)

Module 1 needs the target number of surgical interventions from Module 3.

Use:

```python
patients_chir = m3_result.patients_par_service.get("CHIR", 0)
```

The pipeline must calculate:

```python
n_chir = min(
    len(interventions_disponibles),
    int(patients_chir)
)
```

Then select the highest-priority interventions and pass them to Module 1.

Expected function:

```python
m1_result = solve_module1_plne(
    data,
    config,
    interventions_cibles_df
)
```

### Member 4 – Module 2 (PLM)

Module 2 needs the pharmaceutical budget calculated by Module 3.

Use:

```python
budget_pharma = m3_result.budget_pharma
```

Pass it to Module 2:

```python
m2_result = solve_module2_plm(
    data,
    config,
    demande_hebdo_df,
    budget_pharma
)
```

The weekly demand must be calculated by the pipeline using:
- Planned operations from Module 1.
- Regular patient demand from Module 3.
- Product consumption data.

### Member 5 – Streamlit Interface

Display the results from Module 3:
- Patients per service.
- Budget per service.
- Pharmaceutical budget.
- Equipment allocation.
- Optimization status.

### Member 6 – KPI and Visualization

Use `Module3Result` to visualize:
- Patient allocation.
- Budget allocation.
- MRI and Scanner utilization.
- Dual prices.
- Unmet minimum demand.

Expected function:

```python
plot_allocation_resources(m3_result, data)
```

### Member 7 – Testing

Test Module 3 with different scenarios:
- Normal budget.
- Reduced budget.
- Increased emergency demand.
- MRI or Scanner failure.

Also verify that Modules 1 and 2 correctly receive Module 3 outputs.

## 3. Important Rules for Integration

All members must respect these points:

1. Use the official shared schemas from Member 1.
2. Keep the function signature unchanged.
3. Use the same service IDs (`URG`, `CHIR`, `CARD`, etc.).
4. Use the same equipment IDs (`IRM`, `SCAN`).
5. Budgets and costs must use DT.
6. Equipment availability must use hours.
7. Do not assume patient allocations are integers: Module 3 is a continuous LP.
8. Check the solver status before using its results.
9. Do not modify `models/module3_pl.py` without coordinating with me.
10. Any changes to shared interfaces must be discussed with Member 1.

## 4. Current Development Status

- [x] Initial LP model implemented.
- [x] Gurobi execution tested.
- [x] Initial pytest passed.
- [ ] Detailed constraint validation.
- [ ] Dual price validation.
- [ ] Integration with the official pipeline.
- [ ] Full project testing.

**Main idea:** Module 3 provides the resource allocation decisions. Module 1 uses the surgical target, Module 2 uses the pharmaceutical budget and weekly demand, and Modules 5 and 6 display and analyze the results.
