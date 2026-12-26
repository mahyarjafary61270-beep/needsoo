"""Minimal entry point for Phoenix (Stage b packaged build verification)."""

import flet as ft

from phoenix.constants import (
    APP_NAME,
    APP_VERSION,
    ICON_FILE_NAME,
    SING_BOX_VERSION,
    get_asset_path,
    get_sing_box_path,
)


def main(page: ft.Page) -> None:
    """Initialize the minimal Phoenix Flet window."""
    page.title = APP_NAME
    page.theme_mode = ft.ThemeMode.DARK
    page.bgcolor = "#0E0E12"
    page.window.width = 460
    page.window.height = 380
    page.window.resizable = False

    icon_path = get_asset_path(ICON_FILE_NAME)
    if icon_path.exists():
        page.window.icon = str(icon_path)

    sing_box_path = get_sing_box_path()
    engine_ready = sing_box_path.exists()
    engine_status = (
        f"sing-box v{SING_BOX_VERSION} bundled"
        if engine_ready
        else f"sing-box.exe not found at {sing_box_path}"
    )

    page.vertical_alignment = ft.MainAxisAlignment.CENTER
    page.horizontal_alignment = ft.CrossAxisAlignment.CENTER

    page.add(
        ft.Container(
            padding=28,
            border_radius=16,
            bgcolor="#17171F",
            border=ft.border.all(1, "#FF6A2A44"),
            content=ft.Column(
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=12,
                controls=[
                    ft.Icon(ft.Icons.LOCAL_FIRE_DEPARTMENT, color="#FF6A2A", size=48),
                    ft.Text(
                        f"{APP_NAME} v{APP_VERSION}",
                        size=24,
                        weight=ft.FontWeight.BOLD,
                        color="#FFFFFF",
                    ),
                    ft.Text(
                        "Minimal packaged build ready.",
                        size=14,
                        color="#B8B8C7",
                    ),
                    ft.Container(
                        padding=ft.padding.symmetric(horizontal=12, vertical=6),
                        border_radius=8,
                        bgcolor="#1F242D" if engine_ready else "#2D1B1E",
                        content=ft.Text(
                            engine_status,
                            size=12,
                            color="#4ADE80" if engine_ready else "#F87171",
                        ),
                    ),
                    ft.ElevatedButton(
                        "Quit",
                        bgcolor="#FF5A1F",
                        color="#FFFFFF",
                        on_click=lambda _: page.window.close(),
                    ),
                ],
            ),
        )
    )


if __name__ == "__main__":
    ft.app(target=main)
