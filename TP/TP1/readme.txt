Todo :
Travail avec USS pour privilégier la méthode des sous groupes
si intéret pédagogique confirmé.

Auquel cas :

- Rajouter le mot clé SUBG dans la définition de la library
  XSLIB := LIB: ::
  EDIT 1
  SUBG
- Modifier l'appel à SHI et le remplacer par 
  XSLibAutop := USS: XSLib SYBILTrk :: EDIT 0 PASS 3 MAXST 100 ;
  XSLib := DELETE: XSLib ;
  XSLib := XSLibAutop ;




Proposition de Cell.x2m globalisée
- Paramétrage en Cb, Tfuel, Tmob
- Travail en type K par défaut
- Ajout d'un splitxy sur la géométrie
- Autop via shi sur la même géométrie 


Pour le Calcul d'assemblage 2 fichiers légèrement différents
- un avec syblit pour l'autop : Assemblage.x2m
- un avec la même géométrie (beaucoup plus long) : AssemblageN.x2m
