
import re
import numpy as np
import matplotlib.pyplot as plt

# ============================================================
# PARAMETRES UTILISATEUR
# ============================================================

filename = "EvoAssParamCb.x2m+MCPOMACRO.txt"

# Noms des parametres
name_x = "Burnup"
name_param = "ppmB"

# ============================================================
# LECTURE DU FICHIER
# ============================================================

def read_parameter(lines, parameter_name):

    """Recupere les valeurs d'un parametre pval du fichier."""

    for i, line in enumerate(lines):

        if line.strip() == parameter_name:

            values = []
            j = i + 1

            while j < len(lines) and not lines[j].strip().startswith("->"):

                values += re.findall(
                    r"[-+]?\d*\.?\d+(?:[Ee][-+]?\d+)?",
                    lines[j]
                )
                j += 1

            return np.array([float(v) for v in values])

    raise ValueError(f"Parametre {parameter_name} introuvable")


def read_kinf(lines):

    """Recupere toutes les valeurs de K-INFINITY."""

    values = []

    for i, line in enumerate(lines):

        if line.strip() == "K-INFINITY":

            value = re.findall(
                r"[-+]?\d*\.?\d+(?:[Ee][-+]?\d+)?",
                lines[i + 1]
            )

            if value:
                values.append(float(value[0]))

    return np.array(values)


# Lecture
with open(filename, "r", encoding="latin-1") as f:
    lines = f.readlines()

# Extraction des donnees
BU = read_parameter(lines, "pval00000001")
PARAM = read_parameter(lines, "pval00000002")
KINF = read_kinf(lines)

# ============================================================
# ORGANISATION DES DONNEES
# ============================================================

n_BU = len(BU)
n_PARAM = len(PARAM)

if len(KINF) != n_BU * n_PARAM:
    raise ValueError(
        f"Incoherence : {len(KINF)} valeurs K-infini "
        f"pour {n_BU} x {n_PARAM} calculs attendus."
    )

# Dans ce fichier, les calculs sont organises par valeur
# de PARAM, puis par burnup croissant.
KINF = KINF.reshape(n_PARAM, n_BU)

# ============================================================
# Affichage des resultats dans le terminal
# ============================================================

print("\nTableau des resultats :")
print("-" * 55)
print(f"{'BU':>12} {'Cb (ppm)':>12} {'keff':>15}")
print("-" * 55)

for i, cb in enumerate(PARAM):
    for j, bu in enumerate(BU):
        print(f"{bu:12.2f} {cb:12.2f} {KINF[i, j]:15.8f}")

print("-" * 55)

# ============================================================
# TRACE
# ============================================================

plt.figure(figsize=(9, 6))

for i, param in enumerate(PARAM):

    plt.plot(
        BU,
        KINF[i, :],
        marker="o",
        markersize=4,
        linewidth=1.8,
        label=f"{name_param} = {param:g}"
    )

plt.xlabel("Burnup (MWj/t)", fontsize=12)
plt.ylabel("$k_{\\infty}$", fontsize=12)

plt.title("Evolution de K-infini en fonction du burnup")

plt.grid(True, linestyle="--", alpha=0.5)
plt.legend(title=name_param)

plt.tight_layout()

plt.savefig("Evolution_Kinf.png", dpi=300)

plt.show()
