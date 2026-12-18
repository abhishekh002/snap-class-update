import streamlit as st
import streamlit.components.v1 as components
from src.components.header import LOGO_DATA_URI
from src.components.footer import footer_home
from src.components.dialog_ai_chat import open_ai_learning_dialog
from src.ui.base_layout import style_base_layout, style_sunset

@st.dialog("Classroom walkthrough", width="large")
def _show_home_tutorial():
    components.html(
        """
        <div style="box-sizing:border-box;width:100%;max-width:1080px;margin:0 auto;padding:18px;border:1px solid #ded7c8;border-radius:14px;background:#fffdf8;box-shadow:0 10px 28px rgba(49,61,49,.07);">
            <div style="margin:0 0 14px;padding:2px 0 12px;border-bottom:1px solid #e8e1d3;">
              <div style="margin:0 0 5px;color:#8a7650;font:700 11px/1.4 'DM Sans',sans-serif;letter-spacing:.14em;text-transform:uppercase;">Nexusclass AI · Walkthrough</div>
              <div style="color:#26382e;font:600 22px/1.25 'Lora',Georgia,serif;">A quick tour of your classroom</div>
            </div>
            <iframe
                width="100%"
                height="480"
                src="https://www.youtube.com/embed/3TwQtB3KcM4?rel=0"
                title="SnapClass AI walkthrough"
                frameborder="0"
                allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share"
                referrerpolicy="strict-origin-when-cross-origin"
                allowfullscreen
                style="display:block;width:100%;height:clamp(240px,52vw,480px);border:1px solid #ded7c8;border-radius:10px;background:#f5f3ec;">
            </iframe>
        </div>
        """,
        height=590,
    )


def home_screen():

    style_sunset("home")
    style_base_layout()

    st.markdown("""
        <style>
            .home-inline-logo { margin:0 0 1.35rem; }
            .home-inline-logo img { display:block; width:min(360px,100%); height:auto; }
            .home-intro {
                position:relative;
                display:grid;
                grid-template-columns:minmax(0,1.05fr) minmax(320px,.95fr);
                align-items:center;
                gap:clamp(1.5rem,4vw,4rem);
                box-sizing:border-box;
                width:min(1280px,calc(100% - 2rem));
                margin:.25rem auto 2.2rem;
                padding:clamp(1.5rem,4vw,3.4rem);
                overflow:hidden;
                border:1px solid rgba(130,154,121,.25);
                border-radius:30px;
                background:linear-gradient(118deg,rgba(255,254,250,.96),rgba(238,246,236,.94));
                box-shadow:0 24px 60px rgba(48,66,51,.11), inset 0 1px 0 rgba(255,255,255,.85);
                text-align:left;
            }
            .home-intro:before {
                content:""; position:absolute; width:360px; height:360px; right:-100px; top:-190px;
                border-radius:50%; background:radial-gradient(circle,rgba(216,239,155,.35),transparent 70%);
                pointer-events:none;
            }
            .home-intro .eyebrow {
                display: inline-block;
                margin-bottom: 1rem;
                padding: .45rem .8rem;
                border: 1px solid #cfe0d1;
                border-radius: 999px;
                background: #edf4e9;
                color: #385844;
                font-size: .69rem;
                font-weight: 800;
                letter-spacing: .13em;
            }
            .home-intro h1 {
                max-width:13ch;
                margin:0 0 .85rem !important;
                color: #26382e !important;
                font-family:'Lora',Georgia,serif !important;
                font-size:clamp(2.55rem,5vw,4.25rem) !important;
                letter-spacing:-.055em !important;
                line-height:1.02 !important;
            }
            .home-intro h1 span { color:#287477; }
            .home-intro p {
                max-width:48ch;
                margin:0;
                color: #65746a !important;
                font-size:1.04rem;
                line-height:1.7;
            }
            .home-hero-badges { display:flex; flex-wrap:wrap; gap:.55rem; margin-top:1.4rem; }
            .home-hero-badges span {
                display:inline-flex; align-items:center; gap:.4rem; padding:.48rem .68rem;
                border:1px solid #dce7d9; border-radius:999px; background:rgba(255,255,255,.7);
                color:#526457; font-size:.75rem; font-weight:650;
            }
            .home-hero-badges svg { width:16px; height:16px; color:#287477; }
            .home-hero-art { position:relative; z-index:1; width:100%; max-width:540px; justify-self:end; }
            .home-hero-art svg { display:block; width:100%; height:auto; overflow:visible; }
            .hero-float-a { animation:heroFloat 5.5s ease-in-out infinite; transform-origin:center; }
            .hero-float-b { animation:heroFloat 6.2s ease-in-out -1.7s infinite; transform-origin:center; }
            @keyframes heroFloat { 0%,100% { transform:translateY(0); } 50% { transform:translateY(-7px); } }
            .st-key-home_learning_hub {
                position:relative;
                overflow:hidden;
                box-sizing:border-box;
                width:min(1280px,calc(100% - 2rem));
                margin:1.45rem auto 1rem;
                padding:clamp(1.15rem,2.3vw,1.8rem);
                border:1px solid #cbded4;
                border-left:5px solid #36888a;
                border-radius:24px;
                background:linear-gradient(112deg,#fffefa 8%,#edf6f1 72%,#f5f1e8);
                box-shadow:0 18px 42px rgba(32,58,67,.09),inset 0 1px 0 rgba(255,255,255,.9);
            }
            .st-key-home_learning_hub:after {
                content:""; position:absolute; width:250px; height:250px; right:-90px; top:-145px;
                border-radius:50%; background:radial-gradient(circle,rgba(216,239,155,.34),transparent 72%);
                pointer-events:none;
            }
            .stApp div.st-key-home_learning_hub div[data-testid="stColumn"] {
                min-height:0 !important; padding:0 !important; border:0 !important;
                border-radius:0 !important; background:transparent !important; box-shadow:none !important;
                box-sizing:border-box !important;
            }
            .home-hub-lockup { position:relative; z-index:1; display:flex; align-items:center; gap:1.1rem; }
            .home-hub-mark {
                display:grid; flex:0 0 68px; width:68px; height:68px; place-items:center;
                border:1px solid #cde3df; border-radius:20px;
                background:linear-gradient(145deg,#e4f1ec,#d5e9e2);
                box-shadow:inset 0 1px 0 white,0 8px 18px rgba(40,89,82,.08);
            }
            .home-hub-mark svg { width:38px; height:38px; }
            .home-hub-copy-block { min-width:0; }
            .home-hub-copy-block p { margin-left:0 !important; margin-right:0 !important; }
            .st-key-home_learning_hub .stButton > button {
                position:relative; z-index:2; min-height:3.15rem; width:100%;
                border:1px solid #287477 !important; border-radius:999px !important;
                background:linear-gradient(135deg,#287477,#315b54) !important; color:#fffefa !important;
                box-shadow:0 9px 19px rgba(40,89,82,.2) !important; font-weight:700;
                transition:transform .18s ease,box-shadow .18s ease,background .18s ease;
            }
            .st-key-home_learning_hub .stButton > button:hover {
                transform:translateY(-2px); background:#203a43 !important;
                box-shadow:0 13px 24px rgba(40,89,82,.24) !important;
            }
            .home-hub-kicker {
                margin: 0 0 .35rem;
                color: #287477;
                font-size: .66rem;
                font-weight: 800;
                letter-spacing: .15em;
                text-transform: uppercase;
            }
            .home-hub-title {
                margin: 0 0 .35rem;
                color: #26382e;
                font-family:'Lora',Georgia,serif;
                font-size: clamp(1.25rem,2vw,1.65rem);
                font-weight: 700;
                letter-spacing:-.025em;
            }
            .home-hub-copy {
                margin: 0;
                color: #65746a;
                font-size:.92rem;
                line-height: 1.55;
            }
            .home-hub-tags {
                display: flex;
                flex-wrap: wrap;
                gap: 6px;
                margin-top: .65rem;
            }
            .home-hub-tags span {
                padding: 4px 9px;
                border: 1px solid #d2e5e2;
                border-radius: 999px;
                background: rgba(255,255,255,.72);
                color: #52745c;
                font-size: .72rem;
                font-weight: 600;
            }
            .st-key-home_portal_grid {
                box-sizing:border-box;
                width:min(1280px,calc(100% - 2rem));
                margin:0 auto;
            }
            .portal-copy .portal-kicker {
                display: inline-flex;
                margin: 0 0 .7rem;
                padding: .38rem .7rem;
                border: 1px solid #dce7d9;
                border-radius: 999px;
                background: #eef3eb;
                color: #52745c;
                font-size: .68rem;
                font-weight: 700;
                letter-spacing: .12em;
                text-transform: uppercase;
            }
            .portal-copy h2 {
                margin: 0 0 .4rem !important;
                color: #385844 !important;
                font-size: clamp(1.65rem, 2.6vw, 1.95rem) !important;
                line-height: 1.2 !important;
            }
            .portal-copy h2 a,
            .portal-copy h2 [data-testid="stHeaderLink"] {
                display: none !important;
            }
            .portal-copy > p:not(.portal-kicker) {
                min-height: 2.6rem;
                margin: 0 0 .6rem;
                color: #65746a !important;
                line-height: 1.55;
            }
            .portal-highlights {
                display: flex;
                flex-wrap: wrap;
                gap: 6px;
                margin: .1rem 0 .65rem;
            }
            .portal-highlights span {
                padding: 5px 9px;
                border: 1px solid #e1e7dd;
                border-radius: 999px;
                background: #f7f8f3;
                color: #65746a;
                font-size: .73rem;
                font-weight: 600;
            }
            .portal-art {
                display: grid;
                width: 70px;
                height: 70px;
                margin: .25rem 0 .75rem;
                place-items: center;
                border: 1px solid #d7e2d5;
                border-radius: 21px;
                background: linear-gradient(145deg, #edf3e9, #dce8d9);
                box-shadow: inset 0 1px 0 rgba(255,255,255,.8),
                            0 8px 18px rgba(48,66,51,.06);
                transition: transform .2s ease, box-shadow .2s ease;
            }
            .portal-art svg { width: 40px; height: 40px; }
            .stApp div[data-testid="stColumn"]:has(.portal-copy) {
                border: 1px solid #dce5d9 !important;
                border-top: 4px solid #829a79 !important;
                padding: 1.45rem !important;
                min-height: 0;
                background: linear-gradient(155deg,#fffefa 35%,#f7f8f2) !important;
                transition: transform .2s ease, box-shadow .2s ease;
            }
            .stApp div[data-testid="stColumn"]:has(.portal-student) {
                border-color: #c9e0dd !important;
                border-top-color: #36888a !important;
                background: linear-gradient(155deg,#fffefa 22%,#e8f4f1) !important;
            }
            .stApp div[data-testid="stColumn"]:has(.portal-teacher) {
                border-color: #eadbd1 !important;
                border-top-color: #bd7654 !important;
                background: linear-gradient(155deg,#fffefa 25%,#f8eee7) !important;
            }
            .portal-student .portal-kicker {
                border-color: #cde3df !important;
                background: #e8f4f1 !important;
                color: #287477 !important;
            }
            .stApp div[data-testid="stColumn"]:has(.portal-student) .portal-highlights span {
                border-color: #d2e5e2;
                background: #f4faf8;
            }
            .stApp div[data-testid="stColumn"]:has(.portal-student) .portal-art {
                border-color: #cde3df;
                background: linear-gradient(145deg,#e5f2ef,#cfe7e2);
            }
            .stApp div[data-testid="stColumn"]:has(.portal-student) .stButton > button[kind="primary"] {
                border-color: #287477 !important;
                background: #287477 !important;
            }
            .portal-teacher .portal-kicker {
                border-color: #efddd2 !important;
                background: #fbf0e9 !important;
                color: #a45f43 !important;
            }
            .stApp div[data-testid="stColumn"]:has(.portal-teacher) .portal-highlights span {
                border-color: #eddfd5;
                background: #fff8f3;
            }
            .stApp div[data-testid="stColumn"]:has(.portal-teacher) .portal-art {
                border-color: #ead6c9;
                background: linear-gradient(145deg,#fbf0e9,#f1dfd2);
            }
            .stApp div[data-testid="stColumn"]:has(.portal-teacher) .stButton > button[kind="primary"] {
                border-color: #a96043 !important;
                background: #a96043 !important;
            }
            .stApp div[data-testid="stColumn"]:has(.portal-copy):hover {
                transform: translateY(-4px);
                box-shadow: 0 20px 44px rgba(48,66,51,.13) !important;
            }
            .stApp div[data-testid="stColumn"]:has(.portal-copy) .stButton > button {
                min-height: 2.8rem;
                padding-block: .42rem !important;
                font-size: .96rem;
                letter-spacing: .01em;
                box-shadow: 0 7px 16px rgba(48,66,51,.13);
            }
            @media (max-width: 640px) {
                .home-intro { grid-template-columns:1fr; gap:1rem; margin-bottom:1.5rem; border-radius:22px; }
                .home-intro h1 { max-width:14ch; }
                .home-inline-logo img { width:min(320px,100%); }
                .home-hero-art { max-width:430px; justify-self:center; }
                .home-hub-lockup { align-items:flex-start; gap:.8rem; }
                .home-hub-mark { flex-basis:54px; width:54px; height:54px; border-radius:16px; }
                .home-hub-mark svg { width:32px; height:32px; }
                .portal-copy > p:not(.portal-kicker) { min-height: 0; }
            }
            @media (prefers-reduced-motion: reduce) {
                .hero-float-a, .hero-float-b { animation:none; }
            }
        </style>
        <section class="home-intro">
          <div class="home-intro-copy">
            <div class="home-inline-logo"><img src="__SMARTCLASS_LOGO__" alt="Nexusclass AI logo"></div>
            <span class="eyebrow">SMART LEARNING · CONNECTED CLASSROOMS</span>
            <h1>Your classroom, <span>in sync.</span></h1>
            <p>Bring attendance, study support, and classroom tools together in one welcoming space built for students and teachers.</p>
            <div class="home-hero-badges">
              <span><svg viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="m4 10 4 4 8-8" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>Smarter attendance</span>
              <span><svg viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="M3 5.5c2.5-1 5-.7 7 1v9c-2-1.7-4.5-2-7-1v-9Zm14 0c-2.5-1-5-.7-7 1v9c2-1.7 4.5-2 7-1v-9Z" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/></svg>Learning tools</span>
              <span><svg viewBox="0 0 20 20" fill="none" aria-hidden="true"><circle cx="7" cy="7" r="2.4" stroke="currentColor" stroke-width="1.6"/><path d="M2.8 15c.4-2.2 1.9-3.4 4.2-3.4 1.2 0 2.1.3 2.8.9M13 5.2h4m-2-2v4m-2.3 7.1 1.4 1.4 2.9-3.1" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>Connected classrooms</span>
            </div>
          </div>
          <div class="home-hero-art" role="img" aria-label="Illustration of students learning together with books, classroom notes, and a progress board">
            <svg viewBox="0 0 540 390" fill="none" xmlns="http://www.w3.org/2000/svg">
              <ellipse cx="270" cy="339" rx="202" ry="24" fill="#385844" fill-opacity=".09"/>
              <circle cx="270" cy="186" r="154" fill="#E9F2E5"/>
              <circle cx="390" cy="106" r="58" fill="#D8EF9B" fill-opacity=".46"/>
              <circle cx="133" cy="253" r="42" fill="#F3E6DB"/>
              <g class="hero-float-a" filter="url(#heroShadow)">
                <rect x="87" y="52" width="366" height="218" rx="22" fill="#FFFEFA" stroke="#DCE5D9" stroke-width="2"/>
                <rect x="108" y="76" width="324" height="153" rx="14" fill="#203A43"/>
                <path d="M132 105h113M132 122h76M132 139h93" stroke="#B9D8C0" stroke-width="7" stroke-linecap="round" opacity=".8"/>
                <path d="m277 178 32-31 28 16 42-48" stroke="#D8EF9B" stroke-width="7" stroke-linecap="round" stroke-linejoin="round"/>
                <circle cx="277" cy="178" r="6" fill="#D8EF9B"/><circle cx="309" cy="147" r="6" fill="#D8EF9B"/><circle cx="337" cy="163" r="6" fill="#D8EF9B"/><circle cx="379" cy="115" r="6" fill="#D8EF9B"/>
                <path d="M109 250h322" stroke="#E6ECE1" stroke-width="2"/>
                <circle cx="125" cy="250" r="5" fill="#B97453"/><circle cx="142" cy="250" r="5" fill="#829A79"/><circle cx="159" cy="250" r="5" fill="#36888A"/>
              </g>
              <g class="hero-float-b" filter="url(#heroShadow)">
                <rect x="28" y="158" width="94" height="96" rx="18" fill="#FFFEFA" stroke="#DCE5D9" stroke-width="2"/>
                <circle cx="75" cy="190" r="15" fill="#E7F1EA"/>
                <path d="M67 188a8 8 0 1 1 16 0 8 8 0 0 1-16 0Zm-6 23c1-9 6-13 14-13s13 4 14 13" stroke="#287477" stroke-width="3" stroke-linecap="round"/>
                <circle cx="105" cy="223" r="12" fill="#D8EF9B"/><path d="m100 223 3 3 6-7" stroke="#385844" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/>
              </g>
              <g filter="url(#heroShadow)">
                <rect x="398" y="211" width="112" height="91" rx="17" fill="#FFFEFA" stroke="#E6D4C7" stroke-width="2"/>
                <rect x="414" y="228" width="36" height="45" rx="7" fill="#F4E8DF"/>
                <path d="M422 250h20m-20 8h14" stroke="#B97453" stroke-width="3" stroke-linecap="round"/>
                <path d="M462 236h29m-29 12h22m-22 12h26" stroke="#A9BBA8" stroke-width="4" stroke-linecap="round"/>
                <circle cx="482" cy="281" r="10" fill="#36888A"/><path d="m478 281 3 3 5-6" stroke="white" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
              </g>
              <g filter="url(#heroShadow)">
                <rect x="184" y="263" width="176" height="78" rx="17" fill="#385844"/>
                <path d="M271 282c-13-8-27-8-41-4v40c14-4 28-4 41 5m0-41c13-8 27-8 41-4v40c-14-4-28-4-41 5m0-41v41" stroke="#FFFEFA" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round"/>
                <path d="m304 286 5 5 10-12" stroke="#D8EF9B" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round"/>
              </g>
              <defs>
                <filter id="heroShadow" x="0" y="0" width="560" height="390" filterUnits="userSpaceOnUse" color-interpolation-filters="sRGB"><feDropShadow dx="0" dy="8" stdDeviation="9" flood-color="#26382E" flood-opacity=".11"/></filter>
              </defs>
            </svg>
          </div>
        </section>
    """.replace("__SMARTCLASS_LOGO__", LOGO_DATA_URI), unsafe_allow_html=True)

    st.markdown("""
        <div class="home-portal-heading">
          <p class="kicker">Get started</p>
          <h2>Choose your space</h2>
          <p class="supporting">Open the tools that fit your role.</p>
        </div>
    """, unsafe_allow_html=True)

    with st.container(key="home_portal_grid"):
        col1, col2 = st.columns(2, gap="large")

        with col1:
            st.markdown("""
                <div class="portal-copy portal-student">
                  <div class="portal-card-head">
                    <div class="portal-art" aria-hidden="true">
                      <svg viewBox="0 0 48 48" fill="none" xmlns="http://www.w3.org/2000/svg">
                        <path d="M24 14c-6-4-12-4-17-2v23c5-2 11-2 17 2m0-23c6-4 12-4 17-2v23c-5-2-11-2-17 2m0-23v23" stroke="#385844" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>
                        <path d="M31 14v7l3-2 3 2v-8" fill="#B97453"/>
                      </svg>
                    </div>
                    <div class="portal-card-title">
                      <p class="portal-kicker">For students</p>
                      <h2>Student space</h2>
                    </div>
                  </div>
                  <p class="portal-description">Check in to class and continue learning with your teacher.</p>
                  <div class="portal-highlights"><span>Face ID check-in</span><span>Course notes</span></div>
                </div>
            """, unsafe_allow_html=True)
            if st.button('Student Portal', type='primary', icon=':material/arrow_outward:', icon_position='right', width='stretch'):
                st.session_state['login_type']='student'
                st.rerun()

        with col2:
            st.markdown("""
                <div class="portal-copy portal-teacher">
                  <div class="portal-card-head">
                    <div class="portal-art" aria-hidden="true">
                      <svg viewBox="0 0 48 48" fill="none" xmlns="http://www.w3.org/2000/svg">
                        <path d="m5 17 19-9 19 9-19 9-19-9Z" stroke="#385844" stroke-width="2.6" stroke-linejoin="round"/>
                        <path d="M12 21v11c7 5 17 5 24 0V21l-12 6-12-6Z" fill="#829A79"/>
                        <path d="M42 18v13m0 0-3 5m3-5 3 5" stroke="#B97453" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>
                      </svg>
                    </div>
                    <div class="portal-card-title">
                      <p class="portal-kicker">For teachers</p>
                      <h2>Teacher space</h2>
                    </div>
                  </div>
                  <p class="portal-description">Manage attendance, subjects, notes, and classroom activity.</p>
                  <div class="portal-highlights"><span>AI attendance</span><span>Class tools</span></div>
                </div>
            """, unsafe_allow_html=True)
            if st.button('Teacher Portal', type='primary', icon=':material/arrow_outward:', icon_position='right', width='stretch'):
                st.session_state['login_type']='teacher'
                st.rerun()

    with st.container(key="home_learning_hub"):
        copy_column, open_column, tutorial_column = st.columns(
            [6.8, 1.6, 1.6], vertical_alignment="center", gap="large"
        )
        with copy_column:
            st.markdown("""
                <div class="home-hub-copy-block">
                    <p class="home-hub-kicker">Nexusclass AI · Learning studio</p>
                    <p class="home-hub-title">Learn with purpose. Teach with confidence.</p>
                    <p class="home-hub-copy">Ask questions, build study plans, create practice quizzes, and develop classroom-ready lessons with AI.</p>
                </div>
            """, unsafe_allow_html=True)
        with open_column:
            if st.button(
                "Open AI Studio",
                key="home_ai_dashboard_button",
                icon=":material/arrow_forward:",
                icon_position="right",
                type="primary",
                width="stretch",
            ):
                open_ai_learning_dialog()
        with tutorial_column:
            with st.container(key="home_tutorial_action"):
                if st.button(
                    "Watch tutorial",
                    key="home_tutorial_button",
                    icon=":material/play_circle:",
                    type="secondary",
                    width="stretch",
                ):
                    _show_home_tutorial()

    st.markdown("""
        <style>
            /* The copy side stays opaque while the sky shows through the artwork. */
            .home-intro {
                width:min(1280px,calc(100% - 2rem));
                margin:.5rem auto 1.5rem;
                padding:clamp(1.5rem,4vw,3rem);
                border:1px solid rgba(255,255,255,.65);
                border-radius:16px;
                background:var(--panel);
                background:linear-gradient(104deg, var(--panel) 12%,
                    color-mix(in srgb, var(--panel) 92%, transparent) 38%,
                    color-mix(in srgb, var(--panel) 20%, transparent) 85%);
                box-shadow:0 7px 22px rgba(49,61,49,.05);
            }
            .home-intro:before { display:none; }
            .home-intro h1 { color:var(--ink) !important; letter-spacing:-.04em !important; }
            .home-intro h1 span { color:inherit; }
            .home-intro h1 [data-heading-text] > span { color:var(--action); white-space:nowrap; }
            .home-intro p, .portal-copy > p:not(.portal-kicker) { color:var(--muted) !important; }
            .home-intro .eyebrow {
                border-color:#e4dccb; background:#f8f5ed; color:#7b6744;
                border-radius:8px;
                letter-spacing:.1em;
            }
            .home-hero-badges { gap:.45rem; margin-top:1.1rem; }
            .home-hero-badges span {
                border-color:#e4dccb; border-radius:8px; background:#faf8f2;
                color:#58645b;
            }
            .home-hero-badges svg { color:#8a7650; }
            .home-hero-art svg { filter:saturate(.78); }
            .hero-float-a, .hero-float-b { animation:none !important; }
            .st-key-home_portal_grid { width:min(1280px,calc(100% - 2rem)); }
            .home-portal-heading {
                width:min(1280px,calc(100% - 2rem));
                margin:2rem auto .9rem;
                position:relative;
                isolation:isolate;
            }
            .home-portal-heading::before {
                content:"";
                position:absolute;
                z-index:-1;
                inset:-.65rem auto -.25rem -1rem;
                width:min(36rem, calc(100% + 1rem));
                border-radius:12px;
                background:linear-gradient(102deg, var(--panel) 0%, var(--panel) 44%, transparent 95%);
                opacity:clamp(60%, calc(96% - var(--gold) * .36 + var(--dusk)), 94%);
            }
            .home-portal-heading p { margin:0; }
            .home-portal-heading .kicker {
                margin-bottom:.65rem;
                color:var(--action);
                font-size:.68rem;
                font-weight:750;
                letter-spacing:.12em;
                text-transform:uppercase;
            }
            .home-portal-heading h2 {
                margin:0 0 .55rem !important;
                color:var(--ink) !important;
                font-family:'Lora',Georgia,serif !important;
                font-size:clamp(1.45rem,2.4vw,1.8rem) !important;
                letter-spacing:-.03em !important;
            }
            .home-portal-heading .supporting {
                color:var(--ink) !important;
                font-size:.92rem;
                line-height:1.55;
            }
            .stApp div[data-testid="stColumn"]:has(.portal-copy) {
                min-height:0 !important;
                padding:1.4rem !important;
                border:1px solid var(--edge) !important;
                border-top:3px solid #a58b58 !important;
                border-radius:12px !important;
                background:var(--panel) !important;
                background:color-mix(in srgb, var(--panel) 93%, transparent) !important;
                box-shadow:0 5px 16px rgba(49,61,49,.045) !important;
            }
            .stApp div[data-testid="stColumn"]:has(.portal-copy):hover {
                transform:translateY(-1px);
                box-shadow:0 8px 20px rgba(49,61,49,.075) !important;
            }
            .stApp div[data-testid="stColumn"]:has(.portal-student) {
                border-top-color:#b97453 !important;
            }
            .stApp div[data-testid="stColumn"]:has(.portal-teacher) {
                border-top-color:var(--action) !important;
            }
            .stApp div[data-testid="stColumn"]:has(.portal-student) .stButton > button[kind="primary"],
            .stApp div[data-testid="stColumn"]:has(.portal-teacher) .stButton > button[kind="primary"] {
                border-color:var(--action) !important;
                background:var(--action) !important;
                color:#fffefa !important;
            }
            .stApp div[data-testid="stColumn"]:has(.portal-student) .stButton > button[kind="primary"]:hover,
            .stApp div[data-testid="stColumn"]:has(.portal-teacher) .stButton > button[kind="primary"]:hover {
                border-color:#294a36 !important;
                background:var(--ink) !important;
            }
            .portal-student .portal-kicker,
            .portal-teacher .portal-kicker {
                border-color:#e4dccb !important;
                background:#f8f5ed !important;
                color:#7b6744 !important;
            }
            .portal-copy { display:flex; flex-direction:column; gap:.35rem; }
            .portal-card-head { display:flex; align-items:center; gap:.85rem; margin-bottom:.2rem; }
            .portal-card-title { min-width:0; }
            .portal-card-title .portal-kicker { margin:0 0 .35rem; }
            .portal-card-title h2 {
                color:var(--action) !important;
                margin:0 !important;
                font-size:clamp(1.45rem,2.2vw,1.8rem) !important;
                line-height:1.12 !important;
            }
            .portal-copy .portal-description {
                min-height:0 !important;
                margin:0 0 .35rem !important;
                line-height:1.55;
            }
            .portal-copy .portal-highlights { margin:.15rem 0 .25rem; }
            .portal-copy .portal-highlights span { color:var(--muted); }
            .portal-student .portal-kicker {
                border-color:#e4dccb !important;
                background:#f8f5ed !important;
                color:#7b6744 !important;
            }
            .portal-teacher .portal-kicker {
                border-color:#d8dfd2 !important;
                background:#f1f4ed !important;
                color:#385844 !important;
            }
            .portal-art {
                flex:0 0 58px; width:58px; height:58px; margin:0;
                border-color:#e4dccb; border-radius:12px;
                background:#f5f0e4; box-shadow:none;
            }
            .stApp div[data-testid="stColumn"]:has(.portal-student) .portal-art {
                border-color:#e4dccb; background:#f5f0e4;
            }
            .stApp div[data-testid="stColumn"]:has(.portal-teacher) .portal-art {
                border-color:#d8dfd2; background:#f1f4ed;
            }
            .stApp div[data-testid="stColumn"]:has(.portal-student) .portal-highlights span {
                border-color:#e6dfd2; background:#faf8f2;
            }
            .stApp div[data-testid="stColumn"]:has(.portal-teacher) .portal-highlights span {
                border-color:#dfe3da; background:#f7f8f3;
            }
            .stApp div[data-testid="stColumn"]:has(.portal-copy) .stButton { margin-top:.65rem; }
            .stApp div[data-testid="stColumn"]:has(.portal-copy) .stButton > button {
                min-height:2.8rem;
                border-radius:8px !important;
                box-shadow:none !important;
            }
            .st-key-home_learning_hub {
                width:min(1280px,calc(100% - 2rem));
                margin:1.1rem auto 1rem;
                padding:1.35rem 1.5rem;
                border:0 !important;
                border-radius:14px;
                background:var(--studio) !important;
                box-shadow:inset 0 0 0 1px rgba(255,255,255,.18) !important;
            }
            .st-key-home_learning_hub > div[data-testid="stVerticalBlockBorderWrapper"],
            .st-key-home_learning_hub [data-testid="stVerticalBlock"] {
                background:transparent !important;
            }
            .st-key-home_learning_hub:after { display:none; }
            .home-hub-mark {
                flex-basis:54px; width:54px; height:54px; border-radius:14px;
                border-color:#dce1d6; background:#f1f4ed; box-shadow:none;
            }
            .home-hub-mark svg { width:30px; height:30px; }
            .home-hub-copy-block { display:flex; flex-direction:column; align-items:flex-start; gap:.7rem; }
            .home-hub-copy-block p { margin:0 !important; }
            .home-hub-kicker {
                display:inline-flex; align-items:center;
                padding:.35rem .65rem;
                border:1px solid #e1e4d8; border-radius:999px;
                background:#eef1e9; color:#55715e;
                font-size:.74rem; font-weight:800;
                letter-spacing:.1em; line-height:1.45; text-transform:uppercase;
            }
            .home-hub-title {
                margin:0 !important; font-size:clamp(1.75rem,2.6vw,2rem);
                line-height:1.3;
            }
            .home-hub-copy { max-width:64ch; font-size:1rem; line-height:1.6; text-wrap:pretty; }
            .home-hub-copy-block .home-hub-title { color:#fffdf6; }
            .home-hub-copy-block .home-hub-copy { color:#e0e9e6; }
            .home-hub-copy-block .home-hub-kicker { color:var(--ink); background:var(--panel); }
            .home-hub-tags { gap:8px; margin-top:.2rem; }
            .home-hub-tags span {
                padding:4px 8px; border-color:#e1e4da; border-radius:7px;
                background:#f8f8f4; color:#65746a; font-size:.7rem;
            }
            .st-key-home_learning_hub .stButton > button {
                min-height:2.75rem !important;
                border-radius:11px !important;
                box-shadow:none !important;
                font-size:.9rem !important;
            }
            .st-key-home_learning_hub .stButton > button[kind="primary"] {
                border-color:var(--panel) !important;
                background:var(--panel) !important;
                color:var(--ink) !important;
            }
            .st-key-home_learning_hub .st-key-home_tutorial_action .stButton > button[kind="secondary"] {
                border:1px solid var(--panel) !important;
                background:transparent !important;
                color:#fffdf7 !important;
            }
            .st-key-home_learning_hub .stButton > button[kind="primary"]:hover,
            .st-key-home_learning_hub .st-key-home_tutorial_action .stButton > button[kind="secondary"]:hover {
                border-color:white !important;
                background:white !important;
                color:var(--ink) !important;
            }
            .st-key-home_portal_grid .stButton > button:focus-visible { outline-color:var(--ink) !important; }
            .st-key-home_learning_hub .stButton > button:focus-visible { outline-color:#ffdf9d !important; }
            .st-key-home_learning_hub .stButton > button {
                min-height:2.8rem !important;
                padding-inline:.7rem !important;
                white-space:nowrap;
            }
            .st-key-home_learning_hub [data-testid="stHorizontalBlock"] {
                align-items:center;
                gap:clamp(1rem,2vw,2rem) !important;
            }
            @media (min-width:901px) {
                .st-key-home_learning_hub [data-testid="stColumn"]:has(.home-hub-copy-block) {
                    flex:1 1 0 !important;
                }
                .st-key-home_learning_hub [data-testid="stColumn"]:has(.stButton) {
                    flex:0 0 10rem !important;
                }
            }
            @media (max-width:900px) {
                .st-key-home_learning_hub [data-testid="stHorizontalBlock"] { flex-wrap:wrap; }
                .st-key-home_learning_hub [data-testid="stColumn"] { min-width:100% !important; }
            }
            @media (max-width:640px) {
                .home-intro {
                    width:calc(100% - 1.25rem); padding:1.25rem;
                    background:linear-gradient(105deg, var(--panel) 8%,
                        color-mix(in srgb, var(--panel) 85%, transparent) 66%,
                        color-mix(in srgb, var(--panel) 48%, transparent));
                }
                .st-key-home_portal_grid, .st-key-home_learning_hub { width:calc(100% - 1.25rem); }
                .home-portal-heading { width:calc(100% - 1.25rem); }
                .home-portal-heading::before {
                    inset-inline:-.5rem; background:var(--panel); opacity:.92;
                }
                .st-key-home_learning_hub { padding:1.1rem; }
                .home-hub-lockup { align-items:flex-start; gap:.8rem; }
            }

        </style>
    """, unsafe_allow_html=True)
    footer_home()

