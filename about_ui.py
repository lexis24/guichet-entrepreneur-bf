"""
about_ui.py
Page « À propos » du Guichet de l'Entrepreneur — Burkina Faso.
Composant Shiny Python (ui.modal + navset_tab) avec HTML/CSS/JS inline.
"""

from shiny import ui


def _svg(html_string: str):
    """Helper : injecte du SVG brut via ui.HTML."""
    return ui.HTML(html_string.strip())


def about_modal_ui():
    """
    Retourne la modal « À propos » avec 6 onglets stylisés.
    À appeler depuis le serveur via ui.modal_show(about_modal_ui()).
    """

    # =============================================================================
    # SECTION A — STYLES INLINE SPÉCIFIQUES À LA MODAL
    # =============================================================================
    styles_modal = ui.tags.style("""
        /* -------------------------------------------------------------------------
           EN-TÊTE DE LA MODAL
        ------------------------------------------------------------------------- */
        .about-en-tete {
            text-align: center;
            padding-bottom: 20px;
            margin-bottom: 10px;
            border-bottom: 2px solid #1a5276;
        }
        .about-titre {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            color: #1a5276;
            font-size: 1.9rem;
            font-weight: 700;
            margin-bottom: 6px;
            letter-spacing: -0.5px;
        }
        .about-sous-titre {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            color: #4a5568;
            font-size: 1.05rem;
            font-style: italic;
            margin: 0;
        }
        /* ── DRAPEAU INLINE DANS LE TITRE ────────────────────────────── */
        .header-flag-inline {
            width: 22px;
            height: auto;
            border-radius: 2px;
            vertical-align: middle;
            margin-left: 6px;
            box-shadow: 0 1px 3px rgba(0,0,0,0.15);
            display: inline-block;
        }
        
                /* -------------------------------------------------------------------------
           BOUTON FERMETURE MODAL
        ------------------------------------------------------------------------- */
        .about-modal-close-btn {
            position: absolute;
            top: 10px;
            right: 14px;
            background: none;
            border: none;
            font-size: 22px;
            color: #1a5276;
            cursor: pointer;
            padding: 4px 8px;
            line-height: 1;
            border-radius: 6px;
            transition: background-color 0.15s;
            z-index: 10;
        }
        .about-modal-close-btn:hover {
            background-color: #eaf0f6;
        }

        /* Footer bouton mobile */
        .about-modal-footer-btn {
            width: 100%;
            background-color: #1a5276;
            color: #ffffff;
            border: none;
            border-radius: 8px;
            padding: 12px;
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            font-weight: 600;
            font-size: 1rem;
            cursor: pointer;
            transition: background-color 0.2s;
        }
        .about-modal-footer-btn:hover {
            background-color: #154360;
        }

        /* -------------------------------------------------------------------------
           SURCHARGE DES ONGLETS BOOTSTRAP (nav-tabs)
        ------------------------------------------------------------------------- */
        .about-modal-wrapper .nav-tabs {
            border-bottom: 1px solid #e2e8f0;
            display: flex;
            flex-wrap: wrap;
            gap: 4px;
            padding: 0 4px;
            margin-bottom: 0;
        }
        .about-modal-wrapper .nav-tabs .nav-item {
            margin-bottom: -1px;
        }
        .about-modal-wrapper .nav-tabs .nav-link {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            color: #4a5568;
            font-weight: 500;
            font-size: 0.92rem;
            padding: 10px 16px;
            border: none;
            border-bottom: 3px solid transparent;
            border-radius: 6px 6px 0 0;
            background-color: transparent;
            transition: all 0.2s ease;
        }
        .about-modal-wrapper .nav-tabs .nav-link:hover {
            color: #1a5276;
            background-color: #f4f6f8;
            border-bottom-color: #d6eaf8;
        }
        .about-modal-wrapper .nav-tabs .nav-link.active {
            color: #1a5276;
            background-color: #ffffff;
            border-bottom: 3px solid #1a5276;
            font-weight: 600;
        }

        /* -------------------------------------------------------------------------
           CONTENU DES ONGLETS — TRANSITION FADE-IN
        ------------------------------------------------------------------------- */
        .about-modal-wrapper .tab-content {
            padding: 24px 8px 8px 8px;
            background-color: #ffffff;
            border-radius: 0 0 12px 12px;
        }
        .about-modal-wrapper .tab-pane {
            opacity: 0;
            transform: translateY(8px);
            transition: opacity 0.3s ease, transform 0.3s ease;
        }
        .about-modal-wrapper .tab-pane.active {
            opacity: 1;
            transform: translateY(0);
        }
        .about-tab-animate {
            animation: aboutFadeInUp 0.35s ease forwards;
        }

        /* -------------------------------------------------------------------------
           CLASSES RÉUTILISABLES
        ------------------------------------------------------------------------- */
        .about-hero-visual {
            display: flex;
            justify-content: center;
            align-items: center;
            margin-bottom: 24px;
            min-height: 160px;
        }
        .about-hero-titre {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            color: #1a5276;
            font-size: 1.5rem;
            font-weight: 700;
            text-align: center;
            margin-bottom: 8px;
        }
        .about-hero-sous-titre {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            color: #4a5568;
            font-size: 1rem;
            text-align: center;
            font-style: italic;
            margin-bottom: 24px;
        }

        .about-card {
            background-color: #ffffff;
            border: 1px solid #e2e8f0;
            border-radius: 10px;
            padding: 20px;
            box-shadow: 0 2px 8px rgba(0,0,0,0.06);
            transition: transform 0.2s ease, box-shadow 0.2s ease;
            display: flex;
            flex-direction: column;
            gap: 10px;
        }
        .about-card:hover {
            transform: translateY(-3px);
            box-shadow: 0 6px 16px rgba(0,0,0,0.10);
        }
        .about-card-icone {
            width: 40px;
            height: 40px;
            flex-shrink: 0;
        }
        .about-card-titre {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            color: #1a5276;
            font-size: 1.05rem;
            font-weight: 600;
            margin: 0;
        }
        .about-card-texte {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            color: #4a5568;
            font-size: 0.9rem;
            line-height: 1.5;
            margin: 0;
        }

        .about-grille-cartes {
            display: flex;
            flex-direction: row;
            gap: 16px;
            justify-content: center;
            flex-wrap: wrap;
        }
        .about-grille-cartes .about-card {
            flex: 1 1 240px;
            max-width: 300px;
        }

        /* -------------------------------------------------------------------------
           STEPPER VERTICAL
        ------------------------------------------------------------------------- */
        .about-stepper {
            position: relative;
            padding-left: 36px;
            max-width: 560px;
            margin: 0 auto;
        }
        .about-stepper::before {
            content: "";
            position: absolute;
            left: 14px;
            top: 8px;
            bottom: 8px;
            width: 2px;
            background-color: #1a5276;
            border-radius: 1px;
        }
        .about-step {
            position: relative;
            margin-bottom: 28px;
            opacity: 0;
            transform: translateX(-20px);
        }
        .about-step-animate {
            animation: aboutSlideInLeft 0.4s ease forwards;
        }
        .about-step:nth-child(1).about-step-animate { animation-delay: 0.1s; }
        .about-step:nth-child(2).about-step-animate { animation-delay: 0.25s; }
        .about-step:nth-child(3).about-step-animate { animation-delay: 0.4s; }
        .about-step:nth-child(4).about-step-animate { animation-delay: 0.55s; }

        .about-step-cercle {
            position: absolute;
            left: -30px;
            top: 2px;
            width: 28px;
            height: 28px;
            background-color: #1a5276;
            color: #ffffff;
            border-radius: 50%;
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: 0.8rem;
            font-weight: 700;
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            border: 3px solid #ffffff;
            box-shadow: 0 0 0 2px #1a5276;
        }
        .about-step-titre {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            color: #1a5276;
            font-weight: 600;
            font-size: 1rem;
            margin-bottom: 4px;
        }
        .about-step-texte {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            color: #4a5568;
            font-size: 0.9rem;
            line-height: 1.5;
        }

        /* -------------------------------------------------------------------------
           ACCORDÉONS
        ------------------------------------------------------------------------- */
        .about-accordion {
            max-width: 600px;
            margin: 0 auto;
            display: flex;
            flex-direction: column;
            gap: 10px;
        }
        .about-accordion-item {
            border: 1px solid #e2e8f0;
            border-radius: 8px;
            overflow: hidden;
            background-color: #ffffff;
            transition: border-color 0.2s ease;
        }
        .about-accordion-item.open {
            border-color: #1a5276;
        }
        .about-accordion-header {
            display: flex;
            align-items: center;
            justify-content: space-between;
            padding: 14px 18px;
            background-color: #f4f6f8;
            cursor: pointer;
            transition: background-color 0.2s ease;
            user-select: none;
        }
        .about-accordion-item.open .about-accordion-header {
            background-color: #eaf0f6;
        }
        .about-accordion-header:hover {
            background-color: #eaf0f6;
        }
        .about-accordion-titre {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            color: #2c3e50;
            font-weight: 600;
            font-size: 0.95rem;
            margin: 0;
        }
        .about-accordion-fleche {
            width: 14px;
            height: 14px;
            fill: #1a5276;
            transition: transform 0.3s ease;
            flex-shrink: 0;
        }
        .about-accordion-item.open .about-accordion-fleche {
            transform: rotate(90deg);
        }
        .about-accordion-corps {
            max-height: 0;
            overflow: hidden;
            transition: max-height 0.3s ease, padding 0.3s ease;
            padding: 0 18px;
        }
        .about-accordion-item.open .about-accordion-corps {
            max-height: 300px;
            padding: 14px 18px;
        }
        .about-accordion-texte {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            color: #4a5568;
            font-size: 0.9rem;
            line-height: 1.55;
            margin: 0;
        }

        /* -------------------------------------------------------------------------
           FORMULAIRES
        ------------------------------------------------------------------------- */
        .about-formulaire {
            max-width: 520px;
            margin: 0 auto;
            display: flex;
            flex-direction: column;
            gap: 16px;
        }
        .about-formulaire .form-label {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            color: #2c3e50;
            font-weight: 600;
            font-size: 0.9rem;
            margin-bottom: 6px;
        }
        .about-formulaire .form-control,
        .about-formulaire .form-select {
            border: 1px solid #cbd5e0;
            border-radius: 8px;
            padding: 10px 14px;
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            font-size: 0.92rem;
            color: #2c3e50;
            transition: border-color 0.2s ease, box-shadow 0.2s ease;
        }
        .about-formulaire .form-control:focus,
        .about-formulaire .form-select:focus {
            border-color: #1a5276;
            box-shadow: 0 0 0 3px rgba(26, 82, 118, 0.15);
            outline: none;
        }
        .about-formulaire textarea.form-control {
            min-height: 100px;
            resize: vertical;
        }
        .about-btn-submit {
            background-color: #1a5276;
            color: #ffffff;
            border: none;
            border-radius: 8px;
            padding: 10px 24px;
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            font-weight: 600;
            font-size: 0.95rem;
            cursor: pointer;
            transition: background-color 0.2s ease, transform 0.15s ease;
            align-self: flex-start;
        }
        .about-btn-submit:hover {
            background-color: #2e6da4;
            transform: translateY(-1px);
        }
        .about-btn-submit:active {
            transform: translateY(0);
        }
        .about-btn-submit.about-btn-success {
            background-color: #2e6da4;
        }
        .about-btn-submit:disabled {
            opacity: 0.7;
            cursor: not-allowed;
        }

        /* -------------------------------------------------------------------------
           CARTE CONTACT
        ------------------------------------------------------------------------- */
        .about-contact-carte {
            background-color: #f4f6f8;
            border-radius: 10px;
            padding: 20px;
            text-align: center;
            margin-bottom: 20px;
            border: 1px solid #e2e8f0;
        }
        .about-contact-ligne {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            color: #4a5568;
            font-size: 0.95rem;
            margin: 6px 0;
        }
        .about-contact-ligne a {
            color: #1a5276;
            text-decoration: none;
            font-weight: 500;
            position: relative;
        }
        .about-contact-ligne a::after {
            content: "";
            position: absolute;
            left: 0;
            bottom: -2px;
            width: 0;
            height: 2px;
            background-color: #1a5276;
            transition: width 0.3s ease;
        }
        .about-contact-ligne a:hover::after {
            width: 100%;
        }

        /* -------------------------------------------------------------------------
           ANIMATIONS SVG / VISUELS
        ------------------------------------------------------------------------- */
        .about-svg-pulse {
            animation: aboutPulse 2s ease-in-out infinite;
        }
        .about-svg-float {
            animation: aboutFloat 2.5s ease-in-out infinite;
        }
        .about-svg-bounce {
            animation: aboutBounceIn 0.8s ease forwards, aboutBounceIdle 2s ease-in-out 0.8s infinite;
        }
        .about-hakili-logo {
            animation: aboutPulseScale 3s ease-in-out infinite;
        }

        /* Cadre du logo Hakili Lab. La classe `about-hakili-cadre` était
           posée sur le visuel, mais ses règles vivaient dans www/styles.css,
           qu'aucune page ne charge : le cadre n'apparaissait pas. Elles
           atterrissent ici plutôt que dans app.css parce que l'animation
           `aboutPulseScale` est définie dans cette même feuille. */
        .about-hakili-cadre img {
            width: 140px;
            height: auto;
            border-radius: 50%;
            border: 4px solid #1a5276;
            padding: 10px;
            background-color: #ffffff;
            box-shadow: 0 4px 20px rgba(26, 82, 118, 0.25);
            animation: aboutPulseScale 3s ease-in-out infinite;
            transition: transform 0.3s ease, box-shadow 0.3s ease;
        }
        .about-hakili-cadre img:hover {
            transform: scale(1.05);
            box-shadow: 0 8px 30px rgba(26, 82, 118, 0.35);
        }

        /* -------------------------------------------------------------------------
           KEYFRAMES
        ------------------------------------------------------------------------- */
        @keyframes aboutFadeInUp {
            from { opacity: 0; transform: translateY(12px); }
            to   { opacity: 1; transform: translateY(0); }
        }
        @keyframes aboutSlideInLeft {
            from { opacity: 0; transform: translateX(-20px); }
            to   { opacity: 1; transform: translateX(0); }
        }
        @keyframes aboutPulse {
            0%, 100% { transform: scale(1); opacity: 1; }
            50%      { transform: scale(1.08); opacity: 0.85; }
        }
        @keyframes aboutFloat {
            0%, 100% { transform: translateY(0); }
            50%      { transform: translateY(-8px); }
        }
        @keyframes aboutBounceIn {
            0%   { transform: scale(0.3); opacity: 0; }
            50%  { transform: scale(1.05); }
            70%  { transform: scale(0.95); }
            100% { transform: scale(1); opacity: 1; }
        }
        @keyframes aboutBounceIdle {
            0%, 100% { transform: translateY(0); }
            50%      { transform: translateY(-6px); }
        }
        @keyframes aboutPulseScale {
            0%, 100% { transform: scale(1); }
            50%      { transform: scale(1.03); }
        }

        /* -------------------------------------------------------------------------
           CARTES EN CASCADE (onglet Présentation)
        ------------------------------------------------------------------------- */
        .about-carte-cascade {
            opacity: 0;
            transform: translateY(16px);
        }
        .about-carte-cascade.about-carte-animate {
            animation: aboutFadeInUp 0.4s ease forwards;
        }
        .about-carte-cascade:nth-child(1).about-carte-animate { animation-delay: 0.1s; }
        .about-carte-cascade:nth-child(2).about-carte-animate { animation-delay: 0.25s; }
        .about-carte-cascade:nth-child(3).about-carte-animate { animation-delay: 0.4s; }

        /* -------------------------------------------------------------------------
           MEDIA QUERY MOBILE
        ------------------------------------------------------------------------- */
        @media (max-width: 768px) {
            .about-grille-cartes {
                flex-direction: column;
                align-items: stretch;
            }
            .about-grille-cartes .about-card {
                max-width: 100%;
            }
            .about-stepper {
                padding-left: 32px;
            }
            .about-modal-wrapper .nav-tabs .nav-link {
                padding: 8px 10px;
                font-size: 0.82rem;
            }
            .about-titre {
                font-size: 1.5rem;
            }
        }
    """)

    # =============================================================================
    # SECTION B — JAVASCRIPT INLINE
    # =============================================================================
    script_modal = ui.tags.script("""
        document.addEventListener('DOMContentLoaded', function() {
            // ---------------------------------------------------------------------
            // Gestion des accordéons (toggle classe open + transition max-height)
            // ---------------------------------------------------------------------
            document.querySelectorAll('.about-accordion-header').forEach(function(header) {
                header.addEventListener('click', function() {
                    var item = this.closest('.about-accordion-item');
                    var estOuvert = item.classList.contains('open');

                    document.querySelectorAll('.about-accordion-item.open').forEach(function(ouvert) {
                        if (ouvert !== item) ouvert.classList.remove('open');
                    });

                    if (estOuvert) {
                        item.classList.remove('open');
                    } else {
                        item.classList.add('open');
                    }
                });
            });
            
            // ---------------------------------------------------------------------
    // Vérification taille fichier avant envoi (limite 45 Mo)
    // ---------------------------------------------------------------------
    var fileInput = document.getElementById('sugg_fichier');
    if (fileInput) {
        fileInput.addEventListener('change', function() {
            var maxSize = 45 * 1024 * 1024; // 45 Mo
            if (this.files && this.files[0] && this.files[0].size > maxSize) {
                alert('Le fichier est trop volumineux (' + (this.files[0].size / 1024 / 1024).toFixed(1) + ' Mo). Limite : 45 Mo.');
                this.value = ''; // vide le champ
            }
        });
    }               

            // ---------------------------------------------------------------------
            // Réinitialisation des animations au changement d'onglet
            // ---------------------------------------------------------------------
            var wrapper = document.querySelector('.about-modal-wrapper');
            if (wrapper) {
                wrapper.querySelectorAll('.nav-link').forEach(function(tab) {
                    tab.addEventListener('shown.bs.tab', function(e) {
                        var cible = document.querySelector(e.target.getAttribute('data-bs-target'));
                        if (!cible) return;

                        cible.classList.remove('about-tab-animate');
                        void cible.offsetWidth;
                        cible.classList.add('about-tab-animate');

                        cible.querySelectorAll('.about-carte-cascade').forEach(function(carte) {
                            carte.classList.remove('about-carte-animate');
                            void carte.offsetWidth;
                            carte.classList.add('about-carte-animate');
                        });

                        cible.querySelectorAll('.about-step').forEach(function(step) {
                            step.classList.remove('about-step-animate');
                            void step.offsetWidth;
                            step.classList.add('about-step-animate');
                        });
                    });
                });
            }

            // ---------------------------------------------------------------------
            // Feedback visuel bouton « Suggérer un document »
            // ---------------------------------------------------------------------
            var btnSugg = document.getElementById('sugg_envoyer');
            if (btnSugg) {
                btnSugg.addEventListener('click', function() {
                    var btn = this;
                    var texteOriginal = btn.textContent.trim();
                    if (btn.disabled) return;

                    btn.disabled = true;
                    btn.textContent = 'Envoi en cours…';

                    setTimeout(function() {
                        btn.textContent = '✓ Envoyé !';
                        btn.classList.add('about-btn-success');

                        setTimeout(function() {
                            btn.textContent = texteOriginal;
                            btn.classList.remove('about-btn-success');
                            btn.disabled = false;
                        }, 2000);
                    }, 800);
                });
            }

            // ---------------------------------------------------------------------
            // Feedback visuel bouton « Contact »
            // ---------------------------------------------------------------------
            var btnContact = document.getElementById('contact_envoyer');
            if (btnContact) {
                btnContact.addEventListener('click', function() {
                    var btn = this;
                    var texteOriginal = btn.textContent.trim();
                    if (btn.disabled) return;

                    btn.disabled = true;
                    btn.textContent = 'Envoi en cours…';

                    setTimeout(function() {
                        btn.textContent = '✓ Message envoyé !';
                        btn.classList.add('about-btn-success');

                        setTimeout(function() {
                            btn.textContent = texteOriginal;
                            btn.classList.remove('about-btn-success');
                            btn.disabled = false;
                        }, 2000);
                    }, 800);
                });
            }
        });
    """)

    # =============================================================================
    # SECTION C — ICÔNES SVG INLINE (via ui.HTML)
    # =============================================================================
    def svg_icone(type_icone, classe_css=""):
        """Retourne un SVG inline en HTML brut selon le type demandé."""
        if type_icone == "mission":
            return _svg(f'''
                <svg viewBox="0 0 48 48" width="40" height="40" class="{classe_css}">
                    <circle cx="24" cy="24" r="22" fill="#d6eaf8"/>
                    <circle cx="24" cy="24" r="8" fill="#1a5276"/>
                    <circle cx="24" cy="24" r="3" fill="#ffffff"/>
                </svg>
            ''')
        elif type_icone == "public":
            return _svg(f'''
                <svg viewBox="0 0 48 48" width="40" height="40" class="{classe_css}">
                    <circle cx="16" cy="16" r="7" fill="#1a5276"/>
                    <circle cx="32" cy="16" r="7" fill="#2e6da4"/>
                    <path d="M8,38 Q16,30 24,38 Q32,30 40,38" fill="none" stroke="#1a5276" stroke-width="3" stroke-linecap="round"/>
                </svg>
            ''')
        elif type_icone == "carte":
            return _svg(f'''
                <svg viewBox="0 0 48 48" width="40" height="40" class="{classe_css}">
                    <rect x="6" y="10" width="36" height="28" rx="4" fill="#d6eaf8"/>
                    <path d="M14,30 L20,20 L26,26 L34,14" fill="none" stroke="#1a5276" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/>
                    <circle cx="34" cy="14" r="3" fill="#1a5276"/>
                </svg>
            ''')
        elif type_icone == "innovation":
            return _svg(f'''
                <svg viewBox="0 0 48 48" width="40" height="40" class="{classe_css}">
                    <path d="M24,4 L28,18 L42,18 L30,26 L34,40 L24,32 L14,40 L18,26 L6,18 L20,18 Z" fill="#1a5276"/>
                </svg>
            ''')
        elif type_icone == "ia":
            return _svg(f'''
                <svg viewBox="0 0 48 48" width="40" height="40" class="{classe_css}">
                    <rect x="8" y="8" width="32" height="24" rx="3" fill="#1a5276"/>
                    <rect x="16" y="32" width="16" height="4" rx="1" fill="#2e6da4"/>
                    <rect x="20" y="36" width="8" height="4" rx="1" fill="#2e6da4"/>
                    <circle cx="18" cy="20" r="2" fill="#ffffff"/>
                    <circle cx="30" cy="20" r="2" fill="#ffffff"/>
                    <path d="M20,24 Q24,27 28,24" fill="none" stroke="#ffffff" stroke-width="1.5" stroke-linecap="round"/>
                </svg>
            ''')
        elif type_icone == "afrique":
            return _svg(f'''
                <svg viewBox="0 0 48 48" width="40" height="40" class="{classe_css}">
                    <circle cx="24" cy="24" r="20" fill="#d6eaf8"/>
                    <path d="M22,10 Q28,8 32,14 Q36,20 30,28 Q26,36 20,34 Q14,32 16,24 Q18,16 22,10 Z" fill="#1a5276"/>
                </svg>
            ''')
        return ui.tags.span()

    # =============================================================================
    # SECTION D — CONTENU DES 6 ONGLETS
    # =============================================================================

        # --- ONGLET 1 : PRÉSENTATION -----------------------------------------------
    onglet_presentation = ui.div(
        ui.div(
            _svg('''
                <svg viewBox="0 0 200 200" width="160" height="160" class="about-svg-float">
                    <circle cx="100" cy="100" r="85" fill="#d6eaf8" opacity="0.6"/>
                    <rect x="55" y="70" width="90" height="70" rx="5" fill="#1a5276"/>
                    <polygon points="50,70 100,35 150,70" fill="#2e6da4"/>
                    <rect x="85" y="100" width="30" height="40" rx="3" fill="#ffffff"/>
                    <g class="about-svg-float">
                        <circle cx="100" cy="85" r="7" fill="#ffffff"/>
                        <rect x="93" y="93" width="14" height="18" rx="3" fill="#ffffff" opacity="0.9"/>
                    </g>
                </svg>
            '''),
            class_="about-hero-visual"
        ),
        ui.h3("Le Guichet de l'Entrepreneur", class_="about-hero-titre"),
        ui.p("Votre assistant numérique pour les démarches administratives au Burkina Faso", class_="about-hero-sous-titre"),
        ui.div(
            ui.div(
                svg_icone("mission", "about-card-icone"),
                ui.h4("Notre mission", class_="about-card-titre"),
                ui.p("Faciliter l'accès à l'information administrative officielle et accompagner les entrepreneurs burkinabè dans leurs démarches.", class_="about-card-texte"),
                class_="about-card about-carte-cascade about-carte-animate"
            ),
            ui.div(
                svg_icone("public", "about-card-icone"),
                ui.h4("Public cible", class_="about-card-titre"),
                ui.p("Porteurs de projets, créateurs d'entreprise, artisans et PME en quête de réponses rapides et fiables sur le cadre légal et réglementaire, professionnels des administrations publiques et acteurs du secteur privé, ...", class_="about-card-texte"),
                class_="about-card about-carte-cascade about-carte-animate"  # ← CLASSE AJOUTÉE
            ),
            ui.div(
                ui.tags.img(
                    src="burkina-faso-flag-png-large.png",
                    alt="Burkina Faso",
                    style="width:32px;height:auto;border-radius:3px;display:block;box-shadow:0 1px 4px rgba(0,0,0,0.12);"
                ),
                ui.h4("Couverture", class_="about-card-titre"),
                ui.p("Un accompagnement centré sur le contexte burkinabè, avec des réponses contextualisées aux réalités locales et nationales.", class_="about-card-texte"),
                class_="about-card about-carte-cascade about-carte-animate"
            ),
            class_="about-grille-cartes"
        ),
        class_="about-tab-content"
    )

        # --- ONGLET 2 : UTILISATION ------------------------------------------------
    onglet_utilisation = ui.div(
        ui.div(
            _svg('''
                <svg viewBox="0 0 48 48" width="100" height="100">
                    <rect x="8" y="12" width="32" height="28" rx="6" fill="#1a5276" class="about-svg-pulse"/>
                    <circle cx="16" cy="24" r="2" fill="#ffffff"/>
                    <circle cx="24" cy="24" r="2" fill="#ffffff"/>
                    <circle cx="32" cy="24" r="2" fill="#ffffff"/>
                    <path d="M16,40 L24,48 L32,40" fill="#1a5276"/>
                </svg>
            '''),
            class_="about-hero-visual"
        ),
        ui.h3("Comment utiliser le chatbot?", class_="about-hero-titre"),
        ui.div(
            ui.div(
                ui.div("1", class_="about-step-cercle"),
                ui.div("Posez votre question", class_="about-step-titre"),
                ui.div("Choisissez la thématique appropriée (optionnel) et saisissez votre demande dans le champ de chat. Soyez précis pour obtenir une réponse pertinente.", class_="about-step-texte"),
                class_="about-step about-step-animate"
            ),
            ui.div(
                ui.div("2", class_="about-step-cercle"),
                ui.div("Recevez une réponse claire et structurée", class_="about-step-titre"),
                ui.div("Le chatbot analyse votre requête et vous propose une réponse structurée avec les références utiles.", class_="about-step-texte"),
                class_="about-step about-step-animate" 
            ),
            ui.div(
                ui.div("3", class_="about-step-cercle"),
                ui.div("Téléchargez la conversation", class_="about-step-titre"),
                ui.div("Lorsque vous avez terminé votre discussion, vous pouvez télécharger l'historique de la conversation pour y référer ultérieurement.", class_="about-step-texte"),
                class_="about-step about-step-animate" 
            ),
            ui.div(
                ui.div("4", class_="about-step-cercle"),
                ui.div("Vos suggestions sont les bienvenues", class_="about-step-titre"),
                ui.div("Notez votre expérience et proposez-nous (si vous le souhaitez) de nouveaux documents ou améliorations à nos réponses existantes dans l'onglet de suggestion.", class_="about-step-texte"),
                class_="about-step about-step-animate"
            ),
            class_="about-stepper"
        ),
        class_="about-tab-content"
    )

    # --- ONGLET 3 : TUTORIEL ---------------------------------------------------
    onglet_tutoriel = ui.div(
        ui.div(
            _svg('''
                <svg viewBox="0 0 48 48" width="100" height="100" class="about-svg-pulse">
                    <rect x="6" y="8" width="36" height="26" rx="4" fill="#1a5276"/>
                    <polygon points="20,18 20,28 30,23" fill="#ffffff"/>
                    <rect x="14" y="36" width="20" height="4" rx="2" fill="#2e6da4"/>
                </svg>
            '''),
            class_="about-hero-visual"
        ),
        ui.h3("Guide pas à pas", class_="about-hero-titre"),

        # Vidéo
        ui.div(
            ui.tags.video(
                 ui.tags.source(src="tuto.mp4", type="video/mp4"),
                 controls=True,
                 width="100%",
                 style="border-radius: 10px; display: block;"),
            style="max-width: 600px; margin: 0 auto 24px auto; border-radius: 10px; overflow: hidden; box-shadow: 0 4px 12px rgba(0,0,0,0.1);"
        ),
        class_="about-tab-content"
    )

    # --- ONGLET 4 : HAKILI LAB -------------------------------------------------
    onglet_hakili = ui.div(
        # Visuel et logo
        ui.div(
            ui.tags.img(
                src="logo_hakili.png",
                alt="Logo Hakili Lab",
                style="width: 140px; height: auto; display: block; margin: 0 auto;"
            ),
            class_="about-hero-visual about-hakili-cadre"
        ),
                
        ui.h3("À propos de Hakili Lab", class_="about-hero-titre"),
        ui.div(
            ui.p("Hakili Lab est une EdTech burkinabè qui met l'intelligence artificielle au service d'un enseignement différencié des mathématiques. Sa mission est d'offrir un tutorat ciblé et un encadrement de qualité à moindre coût, pour aider chaque élève à comprendre réellement les mathématiques. Hakili Lab est aussi un laboratoire de recherche en IA et data science. Nous proposons des formations en intelligence artificielle et en sciences des données, et développons des solutions IA conçues pour répondre aux besoins locaux.", class_="about-card-texte", style="text-align:center; max-width:600px; margin:0 auto 20px auto;"),
            class_="about-card", style="max-width:600px; margin:0 auto 20px auto; text-align:center;"
        ),
        ui.div(
            ui.div(
                svg_icone("innovation", "about-card-icone"),
                ui.h4("Innovation", class_="about-card-titre"),
                ui.p("Conception d'outils sur mesure adaptés aux réalités locales et aux besoins spécifiques des utilisateurs.", class_="about-card-texte"),
                class_="about-card"
            ),
            ui.div(
                svg_icone("ia", "about-card-icone"),
                ui.h4("Intelligence Artificielle", class_="about-card-titre"),
                ui.p("Formations en intelligence artificielle et en sciences des données.", class_="about-card-texte"),
                class_="about-card"
            ),
            ui.div(
                ui.tags.img(
                    src="burkina-faso-flag-png-large.png",
                    alt="Burkina Faso",
                    style="width:32px;height:auto;border-radius:3px;display:block;box-shadow:0 1px 4px rgba(0,0,0,0.12);"
                ),
                ui.h4("Impact", class_="about-card-titre"),
                ui.p("Encadrement des élèves avec des approches pédagogiques innovantes.", class_="about-card-texte"),
                class_="about-card"
            ),
            class_="about-grille-cartes"
        ),
        class_="about-tab-content"
    )

        # --- ONGLET 5 : SUGGÉRER UN DOCUMENT ---------------------------------------
    onglet_suggestion = ui.div(
        ui.div(
            _svg('''
                <svg viewBox="0 0 48 48" width="100" height="100">
                    <rect x="10" y="6" width="28" height="36" rx="3" fill="#ffffff" stroke="#1a5276" stroke-width="2.5"/>
                    <path d="M18,6 L18,14 L26,14" fill="none" stroke="#1a5276" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
                    <g class="about-svg-float">
                        <path d="M24,26 L24,18 M20,22 L24,18 L28,22" fill="none" stroke="#2e6da4" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/>
                    </g>
                </svg>
            '''),
            class_="about-hero-visual"
        ),
        ui.h3("Suggérer un document", class_="about-hero-titre"),
        ui.p("Vous avez un document pertinent à proposer ? Nous serions ravis de l'intégrer à notre base de données.", class_="about-hero-sous-titre"),
        ui.div(
            ui.input_text("sugg_nom", "Votre nom", placeholder="Prénom Nom (optionnel)", width="100%"),
            ui.input_text("sugg_email", "Votre adresse e-mail", placeholder="exemple@domaine.bf (optionnel)", width="100%"),
            ui.input_text_area("sugg_desc", "Description du document souhaité", placeholder="Décrivez le type de document, sa finalité et le contexte administratif...(optionnel)", rows=4, width="100%"),
            ui.input_file("sugg_fichier", "Joindre un fichier (optionnel)", multiple=False, accept=[".pdf", ".docx", ".png", ".jpg"], width="100%"),
            ui.input_action_button("sugg_envoyer", "Envoyer la suggestion", class_="about-btn-submit"),
            class_="about-formulaire"
        ),
        class_="about-tab-content"
    )

    # --- ONGLET 6 : CONTACT ----------------------------------------------------
    onglet_contact = ui.div(
        ui.div(
            _svg('''
                <svg viewBox="0 0 48 48" width="100" height="100">
                    <rect x="4" y="12" width="40" height="28" rx="4" fill="#1a5276" class="about-svg-bounce"/>
                    <path d="M4,16 L24,28 L44,16" fill="none" stroke="#ffffff" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/>
                </svg>
            '''),
            class_="about-hero-visual"
        ),
        ui.h3("Nous contacter", class_="about-hero-titre"),
        ui.div(
            ui.p("Une question, une suggestion ou un besoin spécifique ?", class_="about-contact-ligne"),
            ui.p(
                ui.tags.a("info@hakililab.com", href="mailto:info@hakililab.com"),
                class_="about-contact-ligne"
            ),
            
            class_="about-contact-carte"
        ),
        ui.div(
            ui.input_text("contact_nom", "Votre nom", placeholder="Prénom Nom", width="100%"),
            ui.input_text("contact_email", "Votre e-mail", placeholder="exemple@domaine.bf", width="100%"),
            ui.input_text_area("contact_message", "Votre message", placeholder="Écrivez votre message ici...", rows=4, width="100%"),
            ui.input_action_button("contact_envoyer", "Envoyer le message", class_="about-btn-submit"),
            class_="about-formulaire"
        ),
        class_="about-tab-content"
    )

    # =============================================================================
    # SECTION E — ASSEMBLAGE DE LA MODAL
    # =============================================================================
    return ui.modal(
        ui.div(
            styles_modal,
            script_modal,
            # En-tête stylisée
            ui.div(
                ui.tags.button(
                    "✕",
                    class_="about-modal-close-btn",
                    **{"data-bs-dismiss": "modal", "aria-label": "Fermer"}
                ),
                ui.h2("À propos", class_="about-titre"),
                ui.p("Le Guichet de l'Entrepreneur : Burkina Faso", class_="about-sous-titre"),
                ui.tags.img(
                                    src="burkina-faso-flag-png-large.png",
                                    alt="Burkina Faso",
                                    class_="header-flag-inline"
                                ),
                class_="about-en-tete",
                style="position: relative;"
            ),
            # Onglets
            ui.navset_tab(
                ui.nav_panel("Présentation", onglet_presentation),
                ui.nav_panel("Utilisation", onglet_utilisation),
                ui.nav_panel("Tutoriel", onglet_tutoriel),
                ui.nav_panel("Hakili Lab", onglet_hakili),
                ui.nav_panel("Suggérer un document", onglet_suggestion),
                ui.nav_panel("Contact", onglet_contact),
                id="about_tabs"
            ),
            class_="about-modal-wrapper"
        ),
        title=None,
        size="xl",
        easy_close=True,
        fade=True,
        footer=ui.tags.button(
            "Fermer",
            class_="about-modal-footer-btn",
            **{"data-bs-dismiss": "modal"}
        )
    )