import models 
import matplotlib.pyplot as plt

from models.module3_pl import solve_module3_pl
from test_m3 import make_test_data, make_test_config


# 1. Prepare test data
data = make_test_data()
config = make_test_config()

# 2. Run the optimization
result = solve_module3_pl(data, config)

# 3. Display numerical results
print("\n========== MODULE 3 RESULTS ==========")
print("Status:", result.status)
print("Objective:", result.objective_value)
print("Solve time:", result.solve_time_sec, "seconds")

print("\nPatients per service:")
for service, patients in result.patients_par_service.items():
    print(f"{service}: {patients:.3f}")

print("\nBudget per service:")
for service, budget in result.budget_par_service.items():
    print(f"{service}: {budget:.2f}")

print("\nEquipment allocation:")
print(result.heures_equipements_df.to_string(index=False))

print("\nDual prices:")
print(result.prix_duaux)

# 4. Create patient allocation chart
services = list(result.patients_par_service.keys())
patients = list(result.patients_par_service.values())

plt.figure(figsize=(9, 5))

bars = plt.bar(services, patients)

plt.title("Module 3 - Patient Allocation")
plt.xlabel("Hospital Services")
plt.ylabel("Number of Patients")
plt.grid(axis="y", alpha=0.3)

# Display values above bars
for bar in bars:
    height = bar.get_height()
    plt.text(
        bar.get_x() + bar.get_width() / 2,
        height,
        f"{height:.2f}",
        ha="center",
        va="bottom"
    )

plt.tight_layout()

# Save the image
plt.savefig("module3_patients.png", dpi=150)

print("\nChart saved as module3_patients.png")

plt.show()
