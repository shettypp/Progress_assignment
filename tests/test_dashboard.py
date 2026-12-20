"""Streamlit rendering checks without OAuth, provider calls or a database."""

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest

import streamlit_app as dashboard
from app.auth.identity import Account


def render(monkeypatch, role, status="active", metrics=None, runs=None):
    account = Account("id", "org", "team", "Demo", "demo@example.test", role, status)
    reads = {}
    for name, rows in {
        "list_processed_metrics": metrics,
        "list_team_aggregates": [],
        "list_collection_runs": runs,
        "list_users": [],
        "list_teams": [],
        "list_organizations": [],
        "list_tracked_sources": [],
    }.items():
        reads[name] = MagicMock(return_value=rows or [])
        monkeypatch.setattr(dashboard, name, reads[name])
    app = MagicMock()
    app.form_submit_button.return_value = False
    app.button.return_value = False
    app.selectbox.side_effect = lambda label, options, **kwargs: options[0]
    monkeypatch.setattr(dashboard, "st", app)
    dashboard._show_dashboard(MagicMock(), {}, account)
    return app, reads


@pytest.mark.parametrize("status", ["pending", "inactive"])
def test_blocked_accounts_do_not_read_dashboard(monkeypatch, status):
    app, reads = render(monkeypatch, None, status)
    assert app.info.called or app.warning.called
    assert not any(read.called for read in reads.values())


def test_member_history_and_staleness(monkeypatch):
    old = datetime.now(timezone.utc) - timedelta(days=1)
    rows = [
        dict(provider_id=provider, source_id=provider, team_id="team",
             source_name="Demo", metric_name="count", metric_unit="items",
             dimensions={"synthetic": True}, metric_value=value,
             observed_at=old + timedelta(hours=value), successful_collection_at=old)
        for provider in dashboard.PROVIDERS for value in (2, 1)
    ]
    app, reads = render(monkeypatch, "member", metrics=rows)
    assert reads["list_team_aggregates"].called
    assert not reads["list_collection_runs"].called
    assert not reads["list_users"].called
    assert app.warning.call_count == app.dataframe.call_count == 3
    assert all([row["Value"] for row in call.args[0]] == [2] for call in app.dataframe.call_args_list)
    assert app.line_chart.call_count == 3


@pytest.mark.parametrize("role", ["admin", "manager"])
def test_empty_metrics_with_failed_collection(monkeypatch, role):
    run = dict(provider_id="pypi-stats", team_id="team", organization_id="org",
               status="failed", started_at=datetime.now(timezone.utc))
    app, reads = render(monkeypatch, role, runs=[run])
    assert "failure" in app.warning.call_args.args[0]
    assert not app.dataframe.called
    assert reads["list_users"].called
    assert reads["list_organizations"].called == (role == "admin")
