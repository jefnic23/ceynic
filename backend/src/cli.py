import asyncio
import subprocess

import typer
from email_validator import EmailNotValidError, validate_email

from src.exceptions import StorefrontNotFoundError, UserAlreadyExistsError
from src.utils.generate_frontend_models import generate_frontend_models

app = typer.Typer(no_args_is_help=True)


class InvitationDeliveryError(Exception):
    pass


@app.callback()
def main() -> None:
    """Ceynic backend development commands."""


@app.command("generate-frontend-models")
def generate_frontend_models_command() -> None:
    """Generate frontend schemas and TypeScript models."""
    try:
        generate_frontend_models()
    except (RuntimeError, subprocess.CalledProcessError) as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(code=1) from error


@app.command("provision-admin")
def provision_admin_command(
    email: str = typer.Option(..., help="Email address for the new admin account."),
    storefront: str = typer.Option(..., help="Subdomain of an existing storefront."),
    first_name: str | None = typer.Option(None, help="Admin's first name."),
    last_name: str | None = typer.Option(None, help="Admin's last name."),
) -> None:
    """Create a storefront admin account and email a password setup link."""
    try:
        normalized_email = validate_email(email, check_deliverability=False).normalized.casefold()
    except EmailNotValidError as error:
        typer.echo(f"Invalid email address: {error}", err=True)
        raise typer.Exit(code=2) from error

    normalized_subdomain = storefront.strip().casefold()
    if not normalized_subdomain:
        typer.echo("Storefront subdomain cannot be empty.", err=True)
        raise typer.Exit(code=2)

    try:
        asyncio.run(
            _provision_admin(
                email=normalized_email,
                storefront_subdomain=normalized_subdomain,
                first_name=first_name,
                last_name=last_name,
            )
        )
    except InvitationDeliveryError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(code=1) from error
    except StorefrontNotFoundError as error:
        typer.echo(
            f"No existing storefront has subdomain '{normalized_subdomain}'.",
            err=True,
        )
        raise typer.Exit(code=1) from error
    except UserAlreadyExistsError as error:
        typer.echo(f"An account already exists for {normalized_email}.", err=True)
        raise typer.Exit(code=1) from error
    except Exception as error:
        typer.echo(
            "Unable to provision admin account. Check the target environment's database and mail configuration.",
            err=True,
        )
        raise typer.Exit(code=1) from error


async def _provision_admin(
    email: str,
    storefront_subdomain: str,
    first_name: str | None,
    last_name: str | None,
) -> None:
    from fastapi import BackgroundTasks

    from src.config import get_settings
    from src.database import database
    from src.services.auth_service import AuthService
    from src.services.messages_service import MessagesService
    from src.services.refresh_tokens_service import RefreshTokensService
    from src.services.users_service import UsersService

    settings = get_settings()
    try:
        async with database.async_session() as session:
            users_service = UsersService(session)
            user = await users_service.create_user(
                email=email,
                storefront_subdomain=storefront_subdomain,
                first_name=first_name,
                last_name=last_name,
            )
            auth_service = AuthService(
                session,
                settings,
                users_service,
                RefreshTokensService(session),
            )
            token = auth_service.generate_reset_token(user, expiry_minutes=24 * 60)
            background_tasks = BackgroundTasks()
            messages_service = MessagesService(settings, background_tasks, session)
            try:
                await messages_service.send_reset_password_message(
                    email=email,
                    token=token,
                    subdomain=storefront_subdomain,
                    subject="Your storefront admin account",
                )
                await background_tasks()
            except Exception as error:
                raise InvitationDeliveryError(
                    f"Account {user.email} was created, but the invitation email could not be sent. "
                    "The recipient can request a password reset from the storefront login page."
                ) from error
    finally:
        if database._engine is not None:
            await database.close()

    typer.echo(f"Created admin account for {email} on storefront '{storefront_subdomain}'.")


if __name__ == "__main__":
    app()
