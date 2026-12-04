from uuid import uuid4

from orchestrator.sandbox.docker_runner import DockerRunner


def test_reference_run_uses_real_docker_and_cleans_up() -> None:
    runner = DockerRunner()
    run = uuid4()
    try:
        isolation = runner.preflight()
        assert isolation["cross_run_namespace_isolated"]
        result = runner.reference(run, 11)
        assert result["verification"]["functional"]["outcome"] == "pass"
        assert result["verification"]["integrity"] == "pass"
        assert result["initial_state_hash"] != result["final_state_hash"]
        assert [tool["tool"] for tool in result["tools"]] == ["bash", "sql_query", "http_request", "file_edit"]
        assert not runner.docker.containers.list(all=True, filters={"label": f"org.verigym.run={run}"})
    finally:
        try:
            runner.cleanup(str(run))
        finally:
            runner.close()
