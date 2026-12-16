Généralités
Notation des TP1 : A, B, C .... (un étudiant absent au premier cours malade)
Imprimer quelques sujets en plus avec numéro de page !

Discrétisation temporelle
EvoCell.x2m :
- Pourquoi 2x EVALUATE Delt := 50.0
- Quel est le pas de temps préconisé ? 0.5 jour ? Peut-on sortir le xénon : à tester en initialisant le xénon à 0 dans le fuel ?
- Il serait intéressant de leur demander comment le flux évolue
  et pourquoi ?
- Importance de fixer la puissance en évolution

Bilans matières
- On parle bien de bilan atomiques et non pas massique ? (U, Pu, Am, PF) :
(10 GWj/t = 1% de NL qui a fissionné)
- Avec la masse de PF étant déduite de la masse restante ???
- Dans ce cas, il faut sortir les masses de la bibliothèque sauf
  si on fait l'hypothèse masse = A
- Fraction des noyaux pas clair pour moi (on regarde la quantité d'U235)
- Temps caractéristiques équilibre du pu pas clair pour moi aller jusqu'à 70 GWj/t : pour voir l'équilibre du Pu239 et Pu241


Impact de la puissance
- Quel est l'attendu ? (am241 dépend du niveau de puissance,
   car produit par décroissance du pu241 et ne dépend pas directement du flux)
- Contre réaction Doppler comment calcule-t-on (Tf = 300, 600, 900)

- Envoyer à xavier un exemple de module de perturbation !

- Finir TP2 à la fin de la 3eme séance








========================
Le Xénon : temps caractéristique de l'ordre de 10h

Fichier EvoCell.xm2+
Flux level : 3E14 varie	avec le temps  pourquoi !
36 W/g = 36 MW/t
grep -i final => Time et BU


Fichier Micro :
pval  : burnup
ISOTOPESDENS : renvoie la densité isotopique
ENERGY : énergie à 2 groupes
K-INFINITY : kinf

Ntot : sigma_total
Nftot : fission
ng : capture
