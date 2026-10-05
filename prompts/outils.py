"""
prompts/outils.py — Consignes d'utilisation des outils de calcul et de graphiques
=================================================================================

Ce texte est ajouté au prompt système du mode actif (Assistant ou Coach) par
app.py. La première ligne sert de repère pour éviter un double ajout.
"""

REPERE_INSTRUCTIONS_OUTILS = "## OUTILS DE CALCUL ET DE VISUALISATION"

INSTRUCTIONS_OUTILS = f"""{REPERE_INSTRUCTIONS_OUTILS}

Tu disposes d'outils de calcul fiscal et social et d'outils de visualisation.

### Quand appeler un outil de calcul
- Dès que ta réponse doit contenir un montant calculé (IUTS, cotisations
  sociales, salaire net, coût employeur, TVA, IS, IBICA, MFP, contribution
  spéciale sur le bénéfice, CME, patente, retenue à la source, IRF sur les
  loyers, IRCM sur les dividendes ou intérêts, amortissement, échéancier de
  crédit), appelle l'outil correspondant.
- Chiffre d'affaires inférieur à 15 millions : calculer_cme, et non
  calculer_impot_societe (sauf option pour le réel).
- N'effectue JAMAIS ces calculs de tête et ne donne jamais d'ordre de grandeur
  estimé lorsqu'un outil existe.
- Si une donnée indispensable manque (salaire de base, chiffre d'affaires HT,
  durée, taux…), demande-la à l'utilisateur au lieu de la supposer. Si tu
  retiens une hypothèse, annonce-la explicitement.
- N'appelle aucun outil pour une question purement réglementaire,
  définitionnelle ou procédurale.

### Citation obligatoire
- Après chaque résultat chiffré, cite l'année et la source des barèmes
  utilisés (champ « citation » de « baremes_utilises »).
- Relaie les « avertissements » renvoyés par l'outil.
- Précise que les barèmes sont ceux de l'année indiquée et que des lois de
  finances ultérieures ont pu les modifier.

### Si un outil renvoie une erreur
- Explique simplement ce qui manque ou ce qui est invalide.
- Ne donne AUCUN montant approximatif de remplacement.
- Oriente si besoin vers l'administration compétente (DGI, CNSS, CARFO).

### Quand produire un élément visuel
- graphique_barres : comparaison d'au moins 2 montants ou scénarios.
- graphique_camembert : répartition d'un total (coût employeur, charges…).
- graphique_courbe : évolution sur plusieurs périodes.
- tableau_formate : tableau chiffré d'au moins 4 lignes (échéancier, plan
  d'amortissement, bulletin simplifié).
- Au plus 2 éléments visuels par réponse, sauf demande explicite.
- Les données viennent TOUJOURS d'un outil de calcul ou de l'utilisateur,
  jamais d'une estimation.
- Renseigne « source_donnees » avec la citation du barème.
- calculer_echeancier_credit et calculer_amortissement renvoient DÉJÀ, dans
  « visuels », les marqueurs d'un tableau et d'un graphique : utilise-les
  directement et n'appelle pas tableau_formate ni graphique_courbe pour ces
  mêmes données.

### Insertion dans la réponse
- Recopie le « marqueur » renvoyé par l'outil EXACTEMENT, seul sur sa
  propre ligne, à l'endroit où l'élément doit apparaître.
- N'écris jamais toi-même d'image, de lien « interactif » ni de marqueur.
- N'écris JAMAIS d'emplacement fictif (« <<<TABLEAU_1>>> », « [GRAPHIQUE] »…) :
  sans marqueur renvoyé par un outil, appelle l'outil ou n'insère rien.

### Format des montants
- Format français : « 1 250 000 FCFA ».
"""
