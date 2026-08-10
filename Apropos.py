from shiny import ui
from document_suggester import suggestion_tab_ui


def apropos_modal():

    return ui.modal(

        ui.h2("Le Guichet de l'Entrepreneur"),

        ui.navset_tab(

            ui.nav_panel(
                "Présentation",

                ui.h4("Bienvenue"),

                ui.p(
                    """
                    Le Guichet de l'Entrepreneur est un assistant intelligent
                    destiné à répondre aux questions des entrepreneurs burkinabè sur la fiscalité, la création d'entreprise, le droit OHADA, le financement, la douane, le droit du travail et bien plus, en s'appuyant exclusivement sur une base documentaire officielle.
                    """
                )
            ),

            ui.nav_panel(
                "Utilisation",

                ui.tags.ol(
                    ui.tags.li("Choisissez une thématique (facultatif)."),
                    ui.tags.li("Posez votre question."),
                    ui.tags.li("Téléchargez la réponse si besoin.")
                )
            ),

            ui.nav_panel(
                "Tutoriel",
                ui.tags.video(
                    ui.tags.source(src="tuto.mp4", type="video/mp4"),
                    controls=True,
                    preload="metadata",
                    style = "width: 100%; max-height: 600px; border-radius:12px;"
                )
            ),

            ui.nav_panel(
                "Hakili Lab",

                ui.h4("Hakili Lab"),

                ui.p(
                    """
                    Hakili Lab développe des solutions innovantes
                    basées sur l'intelligence artificielle.
                    """
                )
            ),
            ui.nav_panel("Suggérer un document", suggestion_tab_ui()),

            ui.nav_panel(
                "Contact",

                ui.p("Email : info@hakililab.com"),
                ui.p("Site web : https://hakililab.com/"),
                ui.p("Adresse : Ouagadougou Secteur 51, Sinyiri, rue wargaye 30.145, Porte n°234")
            )

        ),

        title="À propos",

        easy_close=True,

        size="xl",

        footer=None

    )