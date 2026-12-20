import streamlit as st

from src.ui import show_html


def get_projected_grade(attendance_pct: float) -> tuple[str, str, str]:
    """Returns (grade_letter, badge_color, advice) based on attendance percentage."""
    if attendance_pct >= 95:
        return ("A+", "#55775d", "Exceptional consistency! You are in the top tier.")
    elif attendance_pct >= 85:
        return ("A", "#55776d", "Strong standing! Keep up this attendance habit.")
    elif attendance_pct >= 75:
        return ("B+", "#5c7185", "Good standing. Meets the mandatory 75% university criteria.")
    elif attendance_pct >= 65:
        return ("C", "#9a7650", "⚠️ Attendance Warning! Risk of being debarred if you miss more classes.")
    else:
        return ("D/F", "#9b5b50", "🚨 Critical Deficit! You are currently below the required threshold.")

def render_gpa_forecaster(subjects_stats: list[dict]):
    """
    Renders the Attendance-to-GPA Impact Forecaster on the Student Dashboard.
    subjects_stats: list of dicts with keys: name, code, total, attended
    """
    if not subjects_stats:
        return

    show_html("learning/forecast_intro.html")

    subject_names = [f"{subject['name']} ({subject['code']})" for subject in subjects_stats]
    selected_index = st.selectbox(
        "Select subject to forecast",
        range(len(subject_names)),
        format_func=lambda index: subject_names[index],
    )
    current = subjects_stats[selected_index]
    total = current["total"]
    attended = current["attended"]
    if total <= 0:
        st.info("No attendance has been recorded for this subject yet.")
        return

    current_pct = round((attended / total) * 100, 1)
    grade, color, advice = get_projected_grade(current_pct)

    requirement_met = attended / total >= 0.75
    needed_for_75 = max(0, 3 * total - 4 * attended)
    status_color = "#55775d" if requirement_met else "#9a7650"
    status_label = "Met" if requirement_met else f"{needed_for_75} more classes needed"
    col_stat1, col_stat2, col_stat3 = st.columns(3, gap="small")
    with col_stat1:
        show_html(
            "learning/forecast_attendance.html",
            current_pct=current_pct,
            attended=attended,
            total=total,
        )
    with col_stat2:
        show_html("learning/forecast_grade.html", color=color, grade=grade)
    with col_stat3:
        show_html(
            "learning/forecast_target.html",
            status_color=status_color,
            status_label=status_label,
            target_detail="On track" if requirement_met else "Attendance target",
        )

    show_html("learning/forecast_advice.html", advice=advice)
    st.markdown("#### What if you attend future classes?")
    future_classes = st.slider(
        "Consecutive classes attended",
        min_value=1,
        max_value=20,
        value=4,
        key=f"attendance_forecast_{current.get('subject_id', selected_index)}",
    )

    simulated_total = total + future_classes
    simulated_attended = attended + future_classes
    simulated_pct = round((simulated_attended / simulated_total) * 100, 1)
    simulated_grade, _, _ = get_projected_grade(simulated_pct)
    delta_pct = round(simulated_pct - current_pct, 1)
    show_html(
        "learning/forecast_scenario.html",
        future_classes=future_classes,
        current_pct=current_pct,
        simulated_pct=simulated_pct,
        delta_pct=f"{delta_pct:+.1f}",
        simulated_grade=simulated_grade,
    )
