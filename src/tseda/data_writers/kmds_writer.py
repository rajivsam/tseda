"""KMDS ontology write utilities for persisting exploratory observations."""

from __future__ import annotations

import os
from pathlib import Path
import tempfile
from typing import Any, Mapping

from kmds.ontology.kmds_ontology import (
    KnowledgeExtractionExperimentationWorkflow,
    ExploratoryObservation,
)
from kmds.tagging.tag_types import ExploratoryTags
from kmds.ontology.intent_types import IntentType
from owlready2 import *
from kmds.utils.load_utils import *

from tseda.evidence_capture import assert_valid_evidence_record, serialize_evidence_record


class KMDSDataWriter:
    """Write and mutate exploratory observations in a KMDS OWL knowledge base."""

    def __init__(self, file_path: str):
        """Load the KMDS ontology from *file_path*.

        Args:
            file_path: Absolute or relative path to an existing ``.xml`` / ``.rdf`` knowledge-base file.
        """
        self._file_path = file_path
        self._onto = self.load_kb()
        return
    
    def load_kb(self) -> Ontology:
        """Load the OWL knowledge base from the configured file path.

        Returns:
            Loaded ontology object.
        """
        onto2 :Ontology = load_kb(self._file_path)
        return onto2

    def _get_workflow(self) -> Workflow:
        """Return the workflow instance belonging to this knowledge base."""
        workflows = [
            item
            for item in KnowledgeExtractionExperimentationWorkflow.instances()
            if getattr(item.namespace, "ontology", None) is self._onto
        ]
        if len(workflows) != 1:
            raise ValueError(
                f"Expected one KMDS workflow in {self._file_path}; "
                f"found {len(workflows)}."
            )
        return workflows[0]
    
    def add_exploratory_obs(self, obs: str, file_path: str) -> None:
        """Append a new exploratory observation to the knowledge base and persist it.

        Args:
            obs: Text of the observation finding.
            file_path: Destination file path used when saving the updated ontology.

        Returns:
            ``None``. The ontology is updated and written to disk.
        """
        the_workflow: Workflow = self._get_workflow()


        
        with self._onto:
        # add the new observation
            observation_count :int = len(the_workflow.has_exploratory_observations)+ 1
            e1 = ExploratoryObservation(namespace=self._onto)

            e1.finding = obs
            e1.finding_sequence = observation_count
            e1.exploratory_observation_type = ExploratoryTags.DATA_QUALITY_OBSERVATION.value
            e1.intent = IntentType.DATA_UNDERSTANDING.value
            the_workflow.has_exploratory_observations.append(e1)

            self._onto.save(file=file_path, format="rdfxml")

        return

    def add_evidence_record(
        self,
        record: Mapping[str, Any],
        file_path: str | None = None,
    ) -> dict[str, str]:
        """Append one structured analysis record and save atomically."""
        assert_valid_evidence_record(record)
        destination = Path(file_path or self._file_path)
        destination.parent.mkdir(parents=False, exist_ok=True)
        the_workflow: Workflow = self._get_workflow()

        with self._onto:
            observation_count = len(the_workflow.has_exploratory_observations) + 1
            observation = ExploratoryObservation(namespace=self._onto)
            observation.finding = serialize_evidence_record(record)
            observation.finding_sequence = observation_count
            observation.exploratory_observation_type = ExploratoryTags.RELEVANCE_OBSERVATION.value
            observation.intent = IntentType.MODEL_EXPLANATION.value
            the_workflow.has_exploratory_observations.append(observation)

        fd, temporary_name = tempfile.mkstemp(
            prefix=f".{destination.name}.",
            suffix=".tmp",
            dir=str(destination.parent),
        )
        os.close(fd)
        temporary_path = Path(temporary_name)
        try:
            self._onto.save(file=str(temporary_path), format="rdfxml")
            os.replace(temporary_path, destination)
        except BaseException:
            temporary_path.unlink(missing_ok=True)
            raise
        return {"run_id": str(record["run_id"]), "destination": str(destination)}


    def delete_exploratory_obs(self, obs_seq: int) -> None:
        """Remove an exploratory observation by its 1-based sequence number.

        Args:
            obs_seq: 1-based index of the observation to delete.

        Returns:
            ``None``. The ontology is updated and written to disk.
        """
        the_workflow: Workflow = self._get_workflow()
        with self._onto:
            del the_workflow.has_exploratory_observations[obs_seq - 1]

            obs_len = len(the_workflow.has_exploratory_observations)
            for idx in range(obs_len):
                the_workflow.has_exploratory_observations[idx].finding_sequence = idx + 1

            self._onto.save(file=self._file_path, format="rdfxml")

        return
    
    def update_exploratory_obs(self, obs: str, obs_seq: int) -> None:
        """Overwrite the finding text of an existing exploratory observation.

        Args:
            obs: Updated observation text.
            obs_seq: 1-based index of the observation to update.

        Returns:
            ``None``. The ontology is updated and written to disk.
        """
        the_workflow: Workflow = self._get_workflow()
        with self._onto:
            the_workflow.has_exploratory_observations[obs_seq - 1].finding = obs

            self._onto.save(file=self._file_path, format="rdfxml")

        return


def save_evidence_record(
    record: Mapping[str, Any],
    destination: str | Path,
) -> dict[str, str]:
    """Create or atomically update a KMDS knowledge base with one record."""
    assert_valid_evidence_record(record)
    path = Path(destination)
    if path.exists():
        return KMDSDataWriter(str(path)).add_evidence_record(record)

    if not path.parent.is_dir():
        raise FileNotFoundError(
            f"KMDS destination directory does not exist: {path.parent}"
        )
    if not path.name:
        raise ValueError("KMDS destination must include a file name.")

    namespace = get_ontology(str(path.resolve()))
    observation = ExploratoryObservation(namespace=namespace)
    observation.finding = serialize_evidence_record(record)
    observation.finding_sequence = 1
    observation.exploratory_observation_type = (
        ExploratoryTags.RELEVANCE_OBSERVATION.value
    )
    observation.intent = IntentType.MODEL_EXPLANATION.value
    workflow = KnowledgeExtractionExperimentationWorkflow(
        str(path),
        namespace=namespace,
    )
    workflow.has_exploratory_observations = [observation]

    fd, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=str(path.parent),
    )
    os.close(fd)
    temporary_path = Path(temporary_name)
    try:
        namespace.save(file=str(temporary_path), format="rdfxml")
        os.replace(temporary_path, path)
    except BaseException:
        temporary_path.unlink(missing_ok=True)
        raise
    return {"run_id": str(record["run_id"]), "destination": str(path)}
