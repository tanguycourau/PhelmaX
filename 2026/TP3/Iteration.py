
import re
import sys
import matplotlib.pyplot as plt
import pandas as pd

# --------------------------------------------------
# Fichier DONJON
# --------------------------------------------------

filename = sys.argv[1] if len(sys.argv) > 1 else "CoreUOXCouple.x2m+"

# Critère de convergence (K)
TERR_CRIT = 1.0

# --------------------------------------------------
# Lecture du fichier
# --------------------------------------------------

iterations = []
terr_max = []
terr_avg = []

current_iteration = None

pattern_iter = re.compile(
    r"DEBUG TCONV ITER\s+(\d+)"
)

pattern_error = re.compile(
    r"DEBUG STAT TERR MAX\s+([-+0-9.eE]+)\s+TERR AVG\s+([-+0-9.eE]+)"
)

with open(filename, "r", errors="replace") as f:

    for line in f:

        # Recherche du numéro d'itération
        match_iter = pattern_iter.search(line)

        if match_iter:
            current_iteration = int(match_iter.group(1))

        # Recherche des erreurs
        match_error = pattern_error.search(line)

        if match_error and current_iteration is not None:

            iterations.append(current_iteration)

            terr_max.append(float(match_error.group(1)))
            terr_avg.append(float(match_error.group(2)))

            current_iteration = None


# --------------------------------------------------
# Vérification
# --------------------------------------------------

if len(iterations) == 0:
    raise RuntimeError(
        "Aucune donnée de convergence trouvée dans le fichier."
    )

print(f"{len(iterations)} itérations détectées.")

# --------------------------------------------------
# Tableau récapitulatif
# --------------------------------------------------

data = pd.DataFrame({
    "Iteration": iterations,
    "TerrMax (K)": terr_max,
    "TerrAvg (K)": terr_avg
})

print("\nHistorique de convergence :")
print(data.to_string(index=False))

# Export CSV
data.to_csv("convergence_DONJON.csv", index=False)

# --------------------------------------------------
# Tracé
# --------------------------------------------------

plt.figure(figsize=(8, 5))

plt.semilogy(
    iterations,
    terr_max,
    "o-",
    label="Erreur maximale"
)

plt.semilogy(
    iterations,
    terr_avg,
    "s-",
    label="Erreur moyenne"
)

# Critère de convergence
plt.axhline(
    TERR_CRIT,
    color="red",
    linestyle="--",
    label=f"Critère de convergence ({TERR_CRIT} K)"
)

plt.xlabel("Itération de couplage")
plt.ylabel("Écart de température (K)")

plt.title("Convergence du couplage DONJON - Thermohydraulique")

plt.grid(True, which="both", linestyle=":")
plt.legend()

plt.tight_layout()

plt.savefig("convergence_DONJON.png", dpi=300)

plt.show()
