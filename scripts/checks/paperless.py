# SPDX-License-Identifier: AGPL-3.0-or-later
# Run by test-templates.py, with its helpers (run, stack_name, …).


def after_deploy():
    """Without the fleet's mail settings, Paperless knows mail is off."""
    c = stack_name("paperless") + "-paperless-1"
    out = run("docker", "exec", c, "python3", "manage.py", "shell", "-c",
              "from django.conf import settings; print('mail', settings.EMAIL_ENABLED, settings.EMAIL_PORT)",
              check=False)
    if "mail False 25" not in out.stdout:
        raise SystemExit(f"paperless: mail should be off without fleet mail settings:\n{out.stdout}{out.stderr}")
