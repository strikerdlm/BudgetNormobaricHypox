#!/usr/bin/env python3
"""Estimate normobaric training gas consumption, capacity and purchases in COP.

Author: Diego Malpica
"""

from decimal import Decimal, InvalidOperation
from fractions import Fraction
from math import ceil


GASES = ("air", "nitrogen", "oxygen")
DEFAULTS = {
    "students_per_week": 20,
    "weeks": 26,
    "session_duration_minutes": 20,
    "recovery_duration_minutes": 5,
    "price_air": 17853,
    "price_nitrogen": 17838,
    "price_oxygen": 19654,
    "contingency_percentage": 0.10,
    "altitude_ft": 25000,
    "air_cylinder_volume": 10,
    "nitrogen_cylinder_volume": 9,
    "oxygen_cylinder_volume": 10,
}


def _quantity(value, label, *, positive=False):
    """Keep finite decimal inputs exact through inventory division and pricing."""
    if isinstance(value, Fraction):
        number = value
    else:
        try:
            decimal = Decimal(str(value))
        except (ValueError, InvalidOperation):
            raise ValueError(f"{label} must be numeric") from None
        if not decimal.is_finite():
            raise ValueError(f"{label} must be finite")
        number = Fraction(decimal)
    if number < 0 or (positive and not number):
        raise ValueError(f"{label} must be {'positive' if positive else 'nonnegative'}")
    return number


def _count(value, label):
    number = _quantity(value, label)
    if number.denominator != 1:
        raise ValueError(f"{label} must be a whole number")
    return int(number)


def _gas_values(values, label, *, positive=False):
    if set(values) != set(GASES):
        raise ValueError(f"{label} requires air, nitrogen and oxygen")
    return {g: _quantity(values[g], f"{g} {label}", positive=positive) for g in GASES}


def _demand(values):
    draw = _gas_values(values, "m³/session")
    if not any(draw.values()):
        raise ValueError("At least one gas must have positive per-session consumption")
    return draw


def _altitude_model(altitude_ft):
    feet = _quantity(altitude_ft, "simulated altitude (ft)")
    metres = feet * Fraction("0.3048")
    flow = min(60, 6 * (1 + max(0, metres - 1500) / Fraction(1000)))
    return feet, metres, flow


def calculate_planning_parameters(altitude_ft):
    """Return the equivalent altitude and the historical budget flow assumption."""
    feet, metres, flow = _altitude_model(altitude_ft)
    pressure = None
    if metres <= 11000:
        pressure = 760 * (1 - 2.25577e-5 * float(metres)) ** 5.25588
    return {
        "altitude_ft": float(feet), "altitude_m": float(metres),
        "pressure_at_altitude_mmHg": pressure, "ventilation_rate_L_per_min": float(flow),
    }


def calculate_physiological_parameters(altitude_ft):
    """Compatibility API. Individual physiological predictions are unavailable."""
    return dict(calculate_planning_parameters(altitude_ft),
                PaO2_mmHg=None, SaO2_percent=None, heart_rate_bpm=None)


def modeled_session_draw(session_duration_minutes, ventilation_rate, recovery_duration_minutes):
    """Return free-gas m³ per student-session using the source budget allowances."""
    flow = _quantity(ventilation_rate, "modeled flow (L/min)", positive=True)
    exposure = _quantity(session_duration_minutes, "exposure minutes", positive=True)
    recovery = _quantity(recovery_duration_minutes, "recovery minutes")
    air = flow * exposure / 1000
    return {"air": air, "nitrogen": air / 20, "oxygen": flow * recovery / 1000}


def consumption_from_draw(draw, sessions_per_week, weeks, prices_cop_m3, contingency_percentage=0.10):
    """Value consumed gas. Draw is m³/session and contingency is a fraction."""
    draw = _demand(draw)
    prices = _gas_values(prices_cop_m3, "price (COP/m³)")
    sessions = _count(sessions_per_week, "sessions/week")
    weeks = _count(weeks, "weeks")
    allowance = _quantity(contingency_percentage, "cost contingency fraction")
    result = {}
    weekly_cost = Fraction(0)
    for gas in GASES:
        weekly_volume = draw[gas] * sessions
        program_volume = weekly_volume * weeks
        weekly_cost += weekly_volume * prices[gas]
        result[f"weekly_{gas}_consumption_m3"] = float(weekly_volume)
        result[f"total_{gas}_consumption_m3"] = float(program_volume)
        result[f"total_cost_{gas}_COP"] = float(program_volume * prices[gas])
    total = weekly_cost * weeks
    result.update(weekly_cost_COP=float(weekly_cost), total_cost_COP=float(total),
                  total_cost_with_contingency_COP=float(total * (1 + allowance)))
    return result


def calculate_gas_consumption(sessions_per_week, weeks, session_duration_minutes, ventilation_rate,
                              recovery_duration_minutes, price_air, price_nitrogen, price_oxygen,
                              contingency_percentage=0.10):
    """Original program-budget API with its existing arguments, units and result keys."""
    draw = modeled_session_draw(session_duration_minutes, ventilation_rate, recovery_duration_minutes)
    return consumption_from_draw(draw, sessions_per_week, weeks,
                                 {"air": price_air, "nitrogen": price_nitrogen, "oxygen": price_oxygen},
                                 contingency_percentage)


def capacity_from_draw(draw, stock_m3):
    """Count whole student-sessions. An unused gas has no individual capacity limit."""
    draw = _demand(draw)
    stock = _gas_values(stock_m3, "usable opening stock (m³)")
    limits = {g: stock[g] // draw[g] for g in GASES if draw[g]}
    capacity = min(limits.values())
    result = {"max_students_total": capacity,
              "limiting_gases": [g for g, n in limits.items() if n == capacity]}
    for gas in GASES:
        result[f"max_students_{gas}"] = limits.get(gas)
        result[f"{gas}_per_session_m3"] = float(draw[gas])
    return result


def calculate_student_capacity(air_cylinder_volume, nitrogen_cylinder_volume, oxygen_cylinder_volume,
                               session_duration_minutes, ventilation_rate, recovery_duration_minutes):
    """Original cylinder-capacity API. Volumes are usable free gas in m³."""
    draw = modeled_session_draw(session_duration_minutes, ventilation_rate, recovery_duration_minutes)
    return capacity_from_draw(draw, {"air": air_cylinder_volume, "nitrogen": nitrogen_cylinder_volume,
                                    "oxygen": oxygen_cylinder_volume})


def calculate_refill_budget(draw, program_sessions, stock_m3, refill_m3, quotes_cop, contingency_percentage=0.10):
    """Budget additional whole refills after usable opening inventory, with carry-forward."""
    draw = _demand(draw)
    sessions = _count(program_sessions, "program sessions")
    stock = _gas_values(stock_m3, "usable opening stock (m³)")
    sizes = _gas_values(refill_m3, "usable m³ per refill", positive=True)
    quotes = _gas_values(quotes_cop, "quoted COP per refill")
    allowance = _quantity(contingency_percentage, "cost contingency fraction")
    result = {}
    cost = Fraction(0)
    for gas in GASES:
        shortfall = max(0, draw[gas] * sessions - stock[gas])
        fills = ceil(shortfall / sizes[gas])
        result[f"{gas}_refills"] = fills
        result[f"{gas}_purchase_COP"] = float(fills * quotes[gas])
        cost += fills * quotes[gas]
    result.update(purchase_cost_COP=float(cost), purchase_with_contingency_COP=float(cost * (1 + allowance)))
    return result


def get_user_input(prompt, default_value=None, value_type=float, *, positive=False):
    while True:
        raw = input(prompt).strip()
        if not raw and default_value is not None:
            return default_value
        try:
            value = value_type(raw)
            _quantity(value, "value", positive=positive)
            return value
        except (ValueError, InvalidOperation) as exc:
            print(f"Invalid input ({exc}). Try again.")


def _ask(label, default=None, value_type=Decimal, *, positive=False):
    suffix = "" if default is None else f" [{default}]"
    return get_user_input(f"{label}{suffix}: ", default, value_type, positive=positive)


def get_basic_inputs():
    return {
        "session_duration_minutes": _ask("Exposure minutes excluding recovery", DEFAULTS["session_duration_minutes"], positive=True),
        "recovery_duration_minutes": _ask("Separate recovery minutes", DEFAULTS["recovery_duration_minutes"]),
        "altitude_ft": _ask("Simulated altitude (ft)", DEFAULTS["altitude_ft"]),
    }


def _modeled_draw(inputs):
    _, _, flow = _altitude_model(inputs["altitude_ft"])
    print(f"Budget model: {float(flow):g} L/min during exposure and recovery. Nitrogen allowance = 5% of air volume.")
    return modeled_session_draw(inputs["session_duration_minutes"], flow, inputs["recovery_duration_minutes"])


def _display(title, values):
    print(f"\n{title}")
    for key, value in values.items():
        if isinstance(value, float):
            value = f"{value:,.2f}" if key.endswith("COP") else f"{value:.10g}"
        elif value is None:
            value = "unused gas" if key.startswith("max_students_") else "outside the pressure model range"
        elif isinstance(value, list):
            value = ", ".join(value)
        print(f"  {key.replace('_', ' ')}: {value}")


def run_physiological_calculation(inputs=None):
    altitude = _ask("Simulated altitude (ft)", DEFAULTS["altitude_ft"]) if inputs is None else inputs["altitude_ft"]
    result = calculate_physiological_parameters(altitude)
    _display("Altitude model for budgeting", {
        "equivalent altitude (ft)": result["altitude_ft"],
        "equivalent altitude (m)": result["altitude_m"],
        "reference atmospheric pressure at equivalent altitude (mmHg)": result["pressure_at_altitude_mmHg"],
        "assumed budget flow (L/min)": result["ventilation_rate_L_per_min"],
    })
    return result


def _schedule():
    return (_ask("Student-sessions per week", DEFAULTS["students_per_week"], int),
            _ask("Weeks", DEFAULTS["weeks"], int))


def _allowance():
    return _ask("Cost contingency fraction (0.10 = 10%)", DEFAULTS["contingency_percentage"])


def _inventory():
    return {g: _ask(f"Usable {g} on hand (free-gas m³)", DEFAULTS[f"{g}_cylinder_volume"]) for g in GASES}


def run_consumption_calculation(draw=None):
    if draw is None:
        draw = _modeled_draw(get_basic_inputs())
    sessions, weeks = _schedule()
    prices = {g: _ask(f"{g.capitalize()} price (COP/m³)", DEFAULTS[f"price_{g}"]) for g in GASES}
    result = consumption_from_draw(draw, sessions, weeks, prices, _allowance())
    _display("Consumed gas and its value in COP", result)
    return result


def run_capacity_calculation(draw=None):
    if draw is None:
        draw = _modeled_draw(get_basic_inputs())
    result = capacity_from_draw(draw, _inventory())
    _display("Capacity in complete student-sessions", result)
    return result


def run_all_calculations():
    inputs = get_basic_inputs()
    parameters = run_physiological_calculation(inputs)
    draw = _modeled_draw(inputs)
    return parameters, run_consumption_calculation(draw), run_capacity_calculation(draw)


def run_inventory_budget():
    mode = _ask("Demand basis (1 = measured m³ per student-session, 2 = budget model)", 1, int)
    if mode == 1:
        draw = _demand({g: _ask(f"Measured {g} per student-session (m³)") for g in GASES})
    elif mode == 2:
        draw = _modeled_draw(get_basic_inputs())
    else:
        raise ValueError("Select demand basis 1 or 2")
    sessions, weeks = _schedule()
    stock = _inventory()
    allowance = _allowance()
    prices = {g: _ask(f"{g.capitalize()} price (COP/m³)", DEFAULTS[f"price_{g}"]) for g in GASES}
    _display("Consumed gas and its value in COP", consumption_from_draw(draw, sessions, weeks, prices, allowance))
    _display("Capacity from opening stock", capacity_from_draw(draw, stock))
    if input("Include a whole-refill purchase quote? [y/N]: ").strip().lower() in ("y", "yes"):
        sizes = {g: _ask(f"Usable {g} per refill (free-gas m³)", DEFAULTS[f"{g}_cylinder_volume"], positive=True)
                 for g in GASES}
        quotes = {g: _ask(f"Supplier quote for one {g} refill (COP)") for g in GASES}
        _display("Additional whole-refill purchases in COP",
                 calculate_refill_budget(draw, sessions * weeks, stock, sizes, quotes, allowance))


def display_menu():
    print("\n=== Normobaric Hypoxia Training Budget Calculator ===")
    print("1. Show reference altitude pressure and assumed budget flow")
    print("2. Calculate modeled gas consumption and cost")
    print("3. Calculate modeled session capacity from stock")
    print("4. Run all historical budget calculations for one scenario")
    print("5. Exit")
    print("6. Budget from inventory, measured or modeled draw, and optional refill quotes")


def main():
    print("Normobaric Hypoxia Training Budget Calculator by Diego Malpica")
    actions = {1: run_physiological_calculation, 2: run_consumption_calculation,
               3: run_capacity_calculation, 4: run_all_calculations, 6: run_inventory_budget}
    while True:
        display_menu()
        choice = _ask("Choice", 1, int)
        if choice == 5:
            return
        if choice in actions:
            try:
                actions[choice]()
            except ValueError as exc:
                print(f"Invalid scenario: {exc}")
        else:
            print("Select a listed menu option.")
        input("\nPress Enter to continue...")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nCalculation interrupted.")
