import pytest
from uuid import UUID

from grp_app.agents.geography.schemas import GeographyResult
from grp_app.db.repositories.routing import RoutingOutcome


@pytest.mark.parametrize("incident_status", ["missing", "ambiguous", "unmatched"])
def test_registered_assumption_can_be_a_routable_location(incident_status):
    geography = GeographyResult(
        location_id=42,
        source="registered_assumption",
        evidence=f"Incident location {incident_status}; registered geography matched record 42",
        uncertainty=[f"Incident location {incident_status}"],
    )

    outcome = RoutingOutcome(
        operation_id=UUID("00000000-0000-0000-0000-000000000001"),
        location_id=geography.location_id,
        department_id=7,
        employee_id=None,
        unresolved_reason="NO_ELIGIBLE_EMPLOYEE",
        rationale="Registered geography provides the routing area",
    )

    assert outcome.location_id == geography.location_id
    assert geography.source == "registered_assumption"


def test_unresolved_location_has_no_selected_location():
    unresolved = GeographyResult(
        location_id=None,
        source="unresolved",
        evidence="Neither incident nor registered geography matched an authoritative record",
        uncertainty=["Location unavailable"],
    )
    outcome = RoutingOutcome(
        operation_id=UUID("00000000-0000-0000-0000-000000000001"),
        location_id=unresolved.location_id,
        department_id=None,
        employee_id=None,
        unresolved_reason="LOCATION_UNRESOLVED",
        rationale="No authoritative location could be established",
    )
    assert outcome.location_id is None


def test_resolved_incident_location_remains_explicit():
    geography = GeographyResult(
        location_id=55,
        source="explicit",
        evidence="Incident locality matched authoritative record 55",
        uncertainty=[],
    )
    assert geography.source == "explicit"
    assert geography.location_id == 55
