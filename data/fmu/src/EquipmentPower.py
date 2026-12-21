"""EquipmentPower: an equipment's battery and thermal mass, as an FMI 2.0 co-simulation slave."""

from pythonfmu import Fmi2Causality, Fmi2Slave, Fmi2Variability, Real


class EquipmentPower(Fmi2Slave):
    author = "SKYVAULT"
    description = (
        "Battery state of charge and body temperature of a powered equipment "
        "under a time-varying electrical load."
    )

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        # parameters
        self.energy_capacity = 15.0  # kWh
        self.usable_fraction = 0.9  # share of the capacity that can be drawn
        self.heat_fraction = 0.75  # heat made per kW drawn
        self.cooling_capacity = 4.0  # kW shed at the temperature limit
        self.thermal_mass = 600.0  # kJ per K
        self.ambient = 25.0  # deg C
        self.temperature_limit = 80.0  # deg C
        # input
        self.power = 0.0  # kW drawn now
        # outputs
        self.state_of_charge = 1.0
        self.temperature = 25.0
        self.energy_used = 0.0  # kWh
        self.depleted = 0.0
        self.overheated = 0.0
        self.peak_temperature = 25.0

        parameter = dict(causality=Fmi2Causality.parameter, variability=Fmi2Variability.tunable)
        for name in ("energy_capacity", "usable_fraction", "heat_fraction",
                     "cooling_capacity", "thermal_mass", "ambient", "temperature_limit"):
            self.register_variable(Real(name, **parameter))
        self.register_variable(Real("power", causality=Fmi2Causality.input))
        for name in ("state_of_charge", "temperature", "energy_used", "depleted",
                     "overheated", "peak_temperature"):
            self.register_variable(Real(name, causality=Fmi2Causality.output))

    def exit_initialization_mode(self):
        self.temperature = self.ambient
        self.peak_temperature = self.ambient
        return True

    def do_step(self, current_time, step_size):
        # step_size in seconds; integrate in steps of at most 10 s
        remaining = float(step_size)
        usable = self.energy_capacity * self.usable_fraction
        while remaining > 1e-9:
            dt = min(10.0, remaining)
            remaining -= dt
            drawn = 0.0 if self.depleted else max(0.0, self.power)
            self.energy_used += drawn * dt / 3600.0
            if self.energy_used >= usable:
                self.energy_used = usable
                self.depleted = 1.0
            self.state_of_charge = 1.0 - self.energy_used / self.energy_capacity
            span = max(1e-6, self.temperature_limit - self.ambient)
            shed = self.cooling_capacity * (self.temperature - self.ambient) / span
            self.temperature += (drawn * self.heat_fraction - shed) * dt / self.thermal_mass
            self.peak_temperature = max(self.peak_temperature, self.temperature)
            if self.temperature >= self.temperature_limit:
                self.overheated = 1.0
        return True
