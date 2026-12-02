"""Model tools: list a Jam's models, run a model version on evidence, fetch a version or a run's receipt.

A model is a Bayesian belief network that CrowdSmart stores as numbered versions.
A KMA's perspective models are not model versions; get_kma_model shows them.
"""

from typing import Annotated, Any

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from crowdsmart_mcp import api
from crowdsmart_mcp.api import ADDS, READS, Id
from crowdsmart_mcp.app import models

BBM = "/api/bbm"

VersionNumber = Annotated[int, Field(ge=1)]


def _named_by_number(
    version_id: str | None, model_id: str | None, version_number: int | None
) -> bool:
    """Whether the arguments name a version by model_id and version_number.

    Raise ToolError unless they name exactly one version, in one of the two ways.
    """
    by_number = model_id is not None and version_number is not None
    partly = model_id is not None or version_number is not None
    if (version_id is not None) == partly or partly != by_number:
        raise ToolError(
            "Name one model version: give version_id, or model_id with version_number."
        )
    return by_number


@models.tool(annotations=ADDS)
async def run_model(
    version_id: str | None = None,
    evidence: dict[str, str] | None = None,
    request_key: str | None = None,
    model_id: str | None = None,
    version_number: VersionNumber | None = None,
    interventions: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Run a model version on evidence and return the probabilities of every variable.

    Name the version by its version_id, or by model_id with version_number.
    CrowdSmart stores each run. The reply is the run's receipt: its "run_id",
    "posteriors" (each variable's distribution over its states), the "evidence"
    and "interventions" as recorded, the "mode", the "request_key", and the
    version that ran (version_id, model_id, version_number, checksum,
    engine_version). get_model_run returns the same receipt later, to you only.
    Only a released version runs: its "status" is "released".

    Evidence is what was observed. An intervention is a variable set to a state
    from outside the model, so that its own causes no longer bear on it. "mode"
    is "posterior" for evidence alone, "intervention" for interventions alone
    and "what-if" for both.

    To retry a run safely, for example after a timeout, send it again with the
    same request_key. CrowdSmart then returns the receipt of the first run,
    with "replayed": true, instead of adding another run.

    When a run fails, the error says why. What to do next:
    - a variable or state that the model does not have: check the names with
      get_model_version. The name of a variable is its "semantic_key";
    - evidence that is impossible under the model, or a variable given as both
      evidence and an intervention: change or remove a piece of evidence;
    - a model too large for exact inference, or a version that is not released:
      this version cannot run;
    - a request key that was already used for a different run: use a new
      request_key;
    - not found: the version does not exist, or you may not read its model. You
      can read a model that you own, a model of a community you belong to, and
      a model that came from a Jam that you can take part in;
    - a model that belongs to a Knowledge Agent's adaptive learning (error
      409): these tools do not serve it, and no other tool here does.

    Args:
        version_id: The model version to run. Omit it when you give model_id
            and version_number.
        evidence: The observed state of each observed variable, for example
            {"rain": "yes"}. Omit it for the probabilities with no evidence.
        request_key: Text of 1 to 200 characters that names this request. Give
            one when you may need to retry. Omit it to have CrowdSmart make one
            and return it.
        model_id: The model, with version_number, in place of version_id.
        version_number: The number of the version of model_id, from 1 up.
        interventions: The state that each intervened variable is set to, for
            example {"sprinkler": "on"}.
    """
    body: dict[str, Any] = (
        {"model_id": model_id, "version_number": version_number}
        if _named_by_number(version_id, model_id, version_number)
        else {"version_id": version_id}
    )
    body["evidence"] = evidence or {}
    if interventions is not None:
        body["interventions"] = interventions
    if request_key is not None:
        body["request_key"] = request_key
    return await api.call("POST", f"{BBM}/runs", json=body)


@models.tool(annotations=READS)
async def get_model_version(
    version_id: Id | None = None,
    model_id: Id | None = None,
    version_number: VersionNumber | None = None,
) -> dict[str, Any]:
    """Fetch one model version exactly as CrowdSmart stores it.

    Name the version by its version_id, or by model_id with version_number.
    The reply has the full "payload": the variables ("nodes") and their states,
    the links ("edges"), the probability tables ("factors") and the source
    bindings. It also has the version's "checksum", "status", "version_number"
    and "model_id". Nothing is summarized, so a copy can be checked against the
    checksum. Not found means that the version does not exist or that you may
    not read its model. These tools do not serve a model that belongs to a
    Knowledge Agent's adaptive learning (error 409).

    Args:
        version_id: The model version, for example from a run's receipt. Omit
            it when you give model_id and version_number.
        model_id: The model, with version_number, in place of version_id.
        version_number: The number of the version of model_id, from 1 up.
    """
    if _named_by_number(version_id, model_id, version_number):
        path = f"{BBM}/models/{model_id}/versions/{version_number}"
    else:
        path = f"{BBM}/versions/{version_id}"
    return await api.call("GET", path)


@models.tool(annotations=READS)
async def get_model_run(run_id: Id) -> dict[str, Any]:
    """Fetch the receipt of a past model run.

    The receipt has what run_model returned, except "replayed": the
    "posteriors", the "evidence" and "interventions", the version that ran, the
    run's "status", "created_at" and "finished_at", and any "error". Only the
    person who made a run can read its receipt, and only while they can still
    read its model. For anyone else, the run is not found. A run made before
    CrowdSmart recorded who made each run can be read by the model's owner and
    by platform administrators.

    Args:
        run_id: The "run_id" from run_model.
    """
    return await api.call("GET", f"{BBM}/runs/{run_id}")


@models.tool(annotations=READS)
async def list_models(jam_id: Id) -> dict[str, Any]:
    """List the models that came from one Jam, with their versions.

    A model is listed by the Jam that proposed it: there is no list of every
    model. A Jam's ID comes from list_jams (jams toolset). Each model has its
    "id" (the model_id), its name and community, and "versions", newest first:
    each with its "id" (the version_id), "version_number", "status",
    "checksum", and the numbers of its variables and links ("node_count",
    "edge_count"). Only the models that you may read are listed, and a model
    that belongs to a Knowledge Agent's adaptive learning is left out. Run a
    version whose status is "released" with run_model, or fetch it whole with
    get_model_version.

    Args:
        jam_id: The Jam that the models came from.
    """
    return await api.call("GET", f"{BBM}/models", params={"origin_jam_id": jam_id})
