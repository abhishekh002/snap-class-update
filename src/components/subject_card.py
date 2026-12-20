from src.ui import show_html


def Subject_card(name, code, section, stats=None, footer_callback=None):
    show_html("shared/subject_card.html", name=name, code=code, section=section, stats=stats)
    if footer_callback:
        footer_callback()
