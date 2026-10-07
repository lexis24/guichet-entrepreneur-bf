
# Banque de questions suggérées par thématique

import random

import config

QUESTIONS_PAR_THEME = {
    "fiscalite_finances_publiques": [
        "Quel est le taux de TVA applicable au Burkina Faso ?",
        "Comment déclarer et payer la TVA ?",
        "Quels sont les impôts dus par une SARL ?",
        "Quels sont les différents régime d'imposition pour les entreprises au Burkina Faso ?",
        "Comment fonctionne le contrôle fiscal au Burkina Faso ?",
        "Quelles sont les exonérations fiscales pour les PME ?",
        "Comment calculer l'impôt sur les bénéfices industriels et commerciaux (BIC) ?",
        "Quelles sont les obligations fiscales d'une entreprise nouvellement créée ?",
        "Comment fonctionne la retenue à la source au Burkina Faso ?",
        "Comment calculer la TVA pour une petite entreprise ?",
        "Quelle est la différence entre impôt sur les sociétés et impôt synthétique ?",
        "Comment se déroule un contrôle fiscal au Burkina Faso ?",
        "Quels documents faut-il conserver en cas de vérification fiscale ?",
        "Qu’est-ce que les prix de transfert ?",
        "Comment déclarer les revenus d’une entreprise individuelle ?",
        "Quels sont les avantages fiscaux prévus par le code des investissements ?",
        "Comment fonctionne la retenue à la source ?",
        "Quels impôts doivent payer les startups ?",
        "Quelle est la différence entre TVA déductible et TVA collectée ?",
        "Quelles sont les sanctions en cas de fraude fiscale ?",
    ],
    "droit_ohada_societes": [
        "Quelles sont les formes juridiques d'entreprise prévues par l'OHADA ?",
        "Comment rédiger les statuts d'une SARL ?",
        "Quels sont les actes uniformes OHADA les plus importants pour un entrepreneur ?",
        "Quelles sont les obligations comptables selon le SYSCOHADA ?",
        "Comment fonctionne le Registre du Commerce et du Crédit Mobilier (RCCM) ?",
        "Quels sont les droits et obligations des associés dans une SARL ?",
        "Comment dissoudre une société selon l'Acte Uniforme OHADA ?",
        "Quelles sont les règles de gouvernance d'une SA ?",
        "Comment créer une SARL selon le droit OHADA ?",
        "Quelle est la différence entre une SA et une SARL ?",
        "Quels sont les documents nécessaires pour immatriculer une entreprise au RCCM ?",
        "Quelles sont les règles de gouvernance d’une société anonyme ?",
        "Comment rédiger les statuts d’une entreprise ?",
        "Qu’est-ce que le SYSCOHADA révisé ?",
        "Comment fonctionne une coopérative selon l’OHADA ?",
        "Quels sont les avantages d’une entreprise individuelle ?",
        "Comment modifier les statuts d’une société ?",
        "Quelles sont les obligations comptables des entreprises ?",
        "Comment fermer légalement une entreprise ?",

    ],
    "entrepreneuriat_creation": [
        "Quelles sont les étapes pour créer une entreprise au Burkina Faso ?",
        "Combien coûte la création d’une entreprise ?",
        "Quel est le coût de création d'une SARL au Burkina Faso ?",
        "Comment obtenir un numéro IFU ?",
        "Quelles sont les formalités au CEFORE ?",
        "Quels documents faut-il pour créer une entreprise individuelle ?",
        "Comment bénéficier de la Charte des PME au Burkina Faso ?",
        "Quelles sont les aides disponibles pour les femmes entrepreneures ?",
        "Comment élaborer un business plan solide ?",
        "Comment rédiger un business plan efficace ?",
        "Quel statut juridique choisir pour une startup ?",
        "Quels sont les secteurs porteurs pour entreprendre ?",
        "Comment obtenir un financement pour son projet ?",
        "Quelles aides existent pour les femmes entrepreneures ?",
        "Comment enregistrer une entreprise au CEFORE ?",
        "Comment transformer une idée en projet rentable ?",
        "Quels sont les éléments clés d’une étude de marché ?",
        "Comment lancer une activité avec un petit budget ?",
        "Quels sont les risques fréquents lors de la création d’entreprise ?"
    ],
    "finance_banque_investissement": [
        "Quels sont les avantages du Code des investissements au Burkina Faso ?",
        "Comment obtenir un crédit bancaire pour une PME ?",
        "Quels sont les fonds de garantie disponibles pour les entrepreneurs ?",
        "Comment accéder aux financements du secteur minier ?",
        "Quelles sont les conditions bancaires pour les entreprises ?",
        "Comment fonctionne le leasing au Burkina Faso ?",
        "Quels organismes financent les startups au Burkina Faso ?",
        "Comment préparer un dossier de demande de financement ?",
        "Comment obtenir un crédit bancaire pour son entreprise ?",
        "Quels documents faut-il fournir à une banque pour un financement ?",
        "Quelle est la différence entre prêt et investissement ?",
        "Comment fonctionne une garantie de crédit ?",
        "Quels secteurs attirent le plus les investisseurs ?",
        "Comment évaluer la rentabilité d’un projet ?",
        "Qu’est-ce que le code des investissements ?",
        "Comment préparer un dossier de financement solide ?",
        "Quels sont les critères d’analyse des banques ?",
        "Quelle différence entre fonds propres et capital social ?",
        "Comment financer une startup sans garantie ?",
        "Quels sont les avantages fiscaux pour les investisseurs ?"
    ],
    "marche_publics":[
        "Comment obtenir un agrément technique pour soumissionner aux marchés publics ?",
        "Quelles sont les pièces administratives exigées pour candidater à un marché public ?",
        "Quels sont les seuils à partir desquels un marché est soumis au contrôle a priori ?",
        "Comment fonctionne l'entente directe et dans quels cas peut-on y recourir ?",
        "Quelles garanties dois-je constituer pour exécuter un marché public ?",
        "Que se passe-t-il si je dépasse le délai d'exécution d'un marché ? Quelles sont les pénalités ?",
        "Comment est calculée et versée la quote-part reversée aux maîtres d'ouvrage délégués ?",
        "Qu'est-ce qu'un Plan de Passation des Marchés (PPM) et comment le lire ?",
        "Comment contester une décision d'attribution de marché que j'estime injuste ?",
        "Quelles sont les conditions pour sous-traiter tout ou partie d'un marché public ?",
        "Comment s'immatriculer dans le système de la commande publique ?"
    ],
    "commerce_douane_normalisation": [
        "Comment importer des marchandises au Burkina Faso ?",
        "Quels sont les droits de douane applicables selon le TEC UEMOA ?",
        "Comment obtenir un certificat de conformité ABNORM ?",
        "Quelles sont les procédures pour exporter des produits ?",
        "Comment soumissionner à un marché public au Burkina Faso ?",
        "Quelles sont les normes de qualité obligatoires pour les produits locaux ?",
        "Comment obtenir une licence d'importation ?",
        "Quels sont les documents requis pour dédouaner une marchandise ?",
        "Comment importer des marchandises légalement ?",
        "Comment calculer les droits de douane ?",
        "Qu’est-ce que le Tarif Extérieur Commun de l’UEMOA ?",
        "Quels documents sont nécessaires pour exporter des produits ?",
        "Comment obtenir un certificat de conformité ?",
        "Quelles normes faut-il respecter pour vendre un produit ?",
        "Comment participer à un marché public ?",
        "Quels sont les régimes douaniers existants ?",
        "Comment fonctionne le dédouanement des marchandises ?",
        "Quelles sont les procédures d’exportation dans l’UEMOA ?",
        "Quel est le rôle de l’ABNORM ?",
        "Comment éviter les blocages en douane ?",
    ],
    "droit_social_travail": [
        "Quelles sont les obligations d'un employeur envers la CNSS ?",
        "Comment calculer les cotisations sociales au Burkina Faso ?",
        "Quels sont les droits des travailleurs selon le Code du travail ?",
        "Comment rédiger un contrat de travail conforme ?",
        "Quelles sont les conditions de licenciement légal ?",
        "Comment fonctionne le congé maternité au Burkina Faso ?",
        "Quelles sont les règles sur le temps de travail et les heures supplémentaires ?",
        "Comment gérer un conflit de travail avec un employé ?",
        "Quels sont les droits d’un salarié selon le code du travail ?",
        "Comment rédiger un contrat de travail ?",
        "Quelle est la différence entre CDD et CDI ?",
        "Comment calculer les cotisations sociales ?",
        "Quelles sont les obligations d’un employeur envers la CNSS ?",
        "Comment déclarer un salarié à la CNSS ?",
        "Quels sont les motifs légaux de licenciement ?",
        "Comment calculer les indemnités de congé ?",
        "Quelles protections existent pour les travailleurs ?",
        "Comment gérer un conflit entre employeur et salarié ?",
        "Qu’est-ce que le sous-emploi ?",
        "Quelles sont les obligations en matière de sécurité au travail ?"
    ],
    "statistiques_etudes_rapports": [
        "Quel est le taux de croissance économique du Burkina Faso ?",
        "Quels sont les secteurs économiques les plus porteurs au Burkina Faso ?",
        "Quelle est l'évolution de l'indice des prix à la consommation (IHPC) ?",
        "Quelles sont les statistiques sur les PME au Burkina Faso ?",
        "Quel est le taux de chômage et de sous-emploi au Burkina Faso ?",
        "Quels sont les principaux indicateurs économiques du Burkina Faso ?",
        "Comment évolue le commerce extérieur du Burkina Faso ?",
        "Quels rapports internationaux analysent l'économie burkinabè ?",
        "Comment interpréter l’IHPC ?",
        "Quels sont les secteurs les plus dynamiques de l’économie burkinabè ?",
        "Comment utiliser les données de l’INSD pour une étude de marché ?",
        "Quels indicateurs économiques suivre avant d’investir ?",
        "Comment analyser l’évolution des prix à la consommation ?",
        "Où trouver des statistiques fiables sur l’emploi ?",
        "Comment réaliser une étude sectorielle ?",
        "Quels sont les impacts de l’inflation sur les entreprises ?",
        "Comment exploiter un rapport économique pour prendre des décisions ?",
        "Quelles sont les tendances récentes de l’entrepreneuriat en Afrique ?",
        "Comment mesurer la croissance d’un marché ?",
        "Quels rapports internationaux sont utiles aux entrepreneurs ?",
    ],
    "services_essentiels_reseaux": [
        "Comment faire brancher mon entreprise au réseau électrique SONABEL et quel est le délai ?",
        "Quels sont les tarifs d'électricité applicables à mon activité industrielle ?",
        "Comment déclarer un sinistre si mes équipements sont endommagés suite à une coupure de courant ?",
        "Quelles sont les démarches pour obtenir un branchement d'eau potable pour mon local commercial ?",
        "Comment résilier mon abonnement électrique si je ferme ou déménage mon entreprise ?",
        "Quels sont les moyens disponibles pour payer mes factures SONABEL ou ONEA ?",
        "Quel opérateur télécom offre les meilleures conditions d'interconnexion pour mon entreprise ?",
        "Comment enregistrer un nom de domaine en .bf pour mon site web ?",
        "Quelles prestations la SONABEL propose-t-elle pour superviser mes travaux d'électricité ou installer un poste de distribution ?",
        "Quelles sont les conditions légales pour ouvrir une station-service de distribution de carburant au Burkina Faso ?",
        "En cas de panne d'eau ou de fuite sur mon branchement ONEA, comment signaler et quel délai d'intervention prévoir ?"
    ]
        
}

# Mapping des labels de thématiques aux clés utilisées dans QUESTIONS_PAR_THEME.
# Repris de config.THEMATIQUES (source unique) : une copie locale avait gardé
# l'ancien libellé « Droit social et travail » après son renommage en
# « Droit social », et le filtre n'affichait plus aucune suggestion.
THEMATIQUES_KEYS = config.THEMATIQUES

# ============================================================
# Banque de CAS PRATIQUES chiffrés (menu « Cas pratique »)
# ------------------------------------------------------------
# Chaque énoncé contient toutes les données nécessaires : le modèle appelle
# directement l'outil de calcul, sans demander de précision. Les résultats
# attendus sont ceux de CALCULS.md, vérifiés par les tests.
# ============================================================

CAS_PRATIQUES_PAR_THEME = {
    "droit_social_travail": [
        "Calcule l'IUTS d'un salarié de catégorie C : salaire de base 200 000 FCFA, "
        "indemnité de logement 50 000, indemnité de transport 25 000, "
        "retenue retraite 15 125, 2 enfants à charge.",
        "Calcule le salaire net et le coût employeur d'un salarié CNSS de catégorie C : "
        "salaire de base 200 000 FCFA, prime de rendement 50 000, sans charge de famille.",
        "Calcule les cotisations CNSS salariales et patronales pour un salaire "
        "de 1 000 000 FCFA par mois.",
        "Calcule les cotisations CARFO d'un agent public en détachement, "
        "salaire indiciaire de 200 000 FCFA par mois.",
    ],
    "fiscalite_finances_publiques": [
        "Calcule la TVA sur une facture de 2 500 000 FCFA HT au taux normal.",
        "Ma SARL a réalisé un bénéfice imposable de 10 000 500 FCFA pour un chiffre "
        "d'affaires HT de 300 000 000 FCFA : combien d'impôts sur le bénéfice dois-je payer ?",
        "J'ai un commerce à Koupéla avec un chiffre d'affaires annuel de 8 000 000 FCFA : "
        "combien de CME dois-je payer ?",
        "Calcule la patente d'une entreprise avec un chiffre d'affaires HT de 60 000 000 FCFA "
        "et une valeur locative annuelle de 2 400 000 FCFA.",
        "Je loue un local commercial 500 000 FCFA HT par mois : combien d'IRF ?",
        "Je paie une prestation de service de 1 000 000 FCFA HT à un prestataire qui a un IFU : "
        "quelle retenue à la source dois-je opérer ?",
        "Ma société verse 10 000 000 FCFA de dividendes : combien d'IRCM ?",
    ],
    "finance_banque_investissement": [
        "Établis l'échéancier d'un crédit de 5 000 000 FCFA sur 24 mois au taux de 12 % "
        "par an, remboursé par mensualités constantes.",
        "Établis le plan d'amortissement linéaire d'un véhicule neuf de 15 000 000 FCFA "
        "sur 5 ans, mis en service le 1er janvier 2026.",
    ],
}

# ============================================================
# Banque de demandes suggérées pour le MODE COACH
# ------------------------------------------------------------
# Le mode Coach n'attend pas une question informative mais un OBJECTIF à
# accompagner. Les formulations sont donc orientées « parcours » plutôt que
# « définition ».
# ============================================================

DEMANDES_COACH_PAR_THEME = {
    "fiscalite_finances_publiques": [
        "Guide-moi étape par étape pour mettre mon entreprise en règle sur le plan fiscal.",
        "Accompagne-moi pour préparer et déposer ma déclaration de TVA.",
        "Aide-moi à choisir le régime d'imposition adapté à mon activité.",
        "Construis-moi une feuille de route pour mes obligations fiscales de première année.",
        "Aide-moi à préparer les documents à fournir en cas de contrôle fiscal.",
    ],
    "droit_ohada_societes": [
        "Guide-moi étape par étape pour créer une SARL.",
        "Aide-moi à choisir entre SA, SARL et entreprise individuelle.",
        "Accompagne-moi dans la préparation des statuts de ma société.",
        "Construis-moi le parcours d'immatriculation au RCCM.",
        "Guide-moi dans la procédure de modification des statuts de ma société.",
        "Accompagne-moi pour fermer légalement mon entreprise.",
    ],
    "entrepreneuriat_creation": [
        "Je veux créer mon entreprise au Burkina Faso : par quoi dois-je commencer ?",
        "Guide-moi étape par étape dans les formalités au CEFORE.",
        "Accompagne-moi pour obtenir mon numéro IFU.",
        "Aide-moi à structurer mon projet entrepreneurial.",
        "Construis-moi une feuille de route pour créer une entreprise individuelle.",
        "Accompagne-moi dans la préparation de mon business plan.",
    ],
    "finance_banque_investissement": [
        "Accompagne-moi pour préparer un dossier de demande de financement bancaire.",
        "Guide-moi dans les démarches pour bénéficier du code des investissements.",
        "Aide-moi à identifier les étapes pour obtenir une garantie de crédit.",
        "Construis-moi un parcours pour financer le lancement de mon activité.",
    ],
    "marche_publics": [
        "Guide-moi étape par étape pour soumissionner à un marché public.",
        "Accompagne-moi pour obtenir un agrément technique.",
        "Aide-moi à réunir les pièces administratives d'une candidature.",
        "Construis-moi le parcours d'immatriculation dans la commande publique.",
        "Guide-moi dans la procédure de contestation d'une attribution de marché.",
    ],
    "commerce_douane_normalisation": [
        "Guide-moi étape par étape pour importer des marchandises.",
        "Accompagne-moi dans la procédure d'exportation de mes produits.",
        "Aide-moi à obtenir un certificat de conformité pour mon produit.",
        "Construis-moi le parcours de dédouanement d'une marchandise.",
        "Accompagne-moi pour obtenir une licence d'importation.",
    ],
    "droit_social_travail": [
        "Guide-moi étape par étape pour embaucher mon premier salarié.",
        "Accompagne-moi pour déclarer un salarié à la CNSS.",
        "Aide-moi à préparer un contrat de travail conforme.",
        "Construis-moi le parcours d'une procédure de licenciement légale.",
        "Accompagne-moi pour mettre mon entreprise en règle sur la sécurité au travail.",
    ],
    "statistiques_etudes_rapports": [
        "Accompagne-moi pour réaliser une étude de marché sur mon secteur.",
        "Guide-moi pour analyser les indicateurs économiques avant d'investir.",
        "Aide-moi à construire une étude sectorielle étape par étape.",
    ],
    "services_essentiels_reseaux": [
        "Guide-moi étape par étape pour raccorder mon local au réseau électrique.",
        "Accompagne-moi pour obtenir un branchement d'eau potable professionnel.",
        "Aide-moi à préparer l'ouverture d'une station-service.",
        "Construis-moi le parcours pour enregistrer un nom de domaine .bf.",
        "Accompagne-moi pour résilier mes abonnements en cas de fermeture.",
    ],
}


#: Nombre de suggestions présentées quand AUCUNE thématique n'est choisie.
#: Sans thématique, la banque compte 160 questions (mode Assistant) : une
#: liste de cette taille n'est pas parcourable. On propose un panachage
#: court, équilibré entre thématiques, que l'utilisateur peut renouveler en
#: changeant de filtre. Dès qu'une thématique est sélectionnée, la liste
#: complète de cette thématique est affichée (≈20 questions).
NB_SUGGESTIONS_SANS_THEME = 9


def _panachage(banque: dict, total: int) -> list:
    """Sélectionne un échantillon varié : une question par thématique, en tour.

    Le tirage est aléatoire à l'intérieur de chaque thématique, mais la
    répartition entre thématiques est garantie — on ne veut pas neuf
    questions de fiscalité.
    """
    par_theme = {
        cle: random.sample(questions, len(questions))
        for cle, questions in banque.items()
        if questions
    }

    echantillon = []
    tour = 0
    while len(echantillon) < total and par_theme:
        for cle in list(par_theme):
            if tour < len(par_theme[cle]):
                echantillon.append(par_theme[cle][tour])
                if len(echantillon) >= total:
                    break
        tour += 1
        if tour > max((len(v) for v in par_theme.values()), default=0):
            break
    return echantillon


def get_questions_suggerees(themes_labels: list, mode: str = "assistant") -> list:
    """
    Retourne la liste de questions suggérées selon les thématiques choisies.

    - Si themes_labels est vide → un panachage court et varié
      (``NB_SUGGESTIONS_SANS_THEME``), plutôt que les 160 questions de la
      banque, illisibles dans un menu déroulant
    - Si une ou plusieurs thématiques → toutes les questions de ces
      thématiques (comportement inchangé)
    - ``mode`` vaut "assistant" (défaut, comportement historique) ou "coach" :
      en mode Coach, les suggestions sont des objectifs à accompagner plutôt
      que des questions informatives.
    """
    banque = (
        DEMANDES_COACH_PAR_THEME
        if str(mode).strip().lower() == "coach"
        else QUESTIONS_PAR_THEME
    )

    if not themes_labels:
        return _panachage(banque, NB_SUGGESTIONS_SANS_THEME)

    # Filtrer selon les thématiques choisies
    questions_filtrees = []
    for label in themes_labels:
        key = THEMATIQUES_KEYS.get(label)
        if key and key in banque:
            questions_filtrees.extend(banque[key])

    return questions_filtrees


def get_cas_pratiques(themes_labels: list, mode: str = "assistant") -> list:
    """
    Retourne les cas pratiques chiffrés selon les thématiques choisies.

    - Si themes_labels est vide → tous les cas (la banque est courte)
    - Si une ou plusieurs thématiques → les cas de ces thématiques ; liste
      vide si aucune n'a de cas pratique
    - En mode Coach → aucun cas : ce mode accompagne des démarches, il ne
      présente pas de calculs
    """
    if str(mode).strip().lower() == "coach":
        return []

    if not themes_labels:
        cles = list(CAS_PRATIQUES_PAR_THEME)
    else:
        cles = [THEMATIQUES_KEYS.get(label) for label in themes_labels]

    cas = []
    for cle in cles:
        cas.extend(CAS_PRATIQUES_PAR_THEME.get(cle, []))
    return cas


def toutes_les_questions(mode: str = "assistant") -> list:
    """Banque complète, sans échantillonnage (tests, outillage, export)."""
    banque = (
        DEMANDES_COACH_PAR_THEME
        if str(mode).strip().lower() == "coach"
        else QUESTIONS_PAR_THEME
    )
    toutes = []
    for questions in banque.values():
        toutes.extend(questions)
    return toutes