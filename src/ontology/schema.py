"""Core ontology schema for job-demand knowledge graph (v0.1)."""

from dataclasses import dataclass
from typing import Literal

EntityType = Literal[
    "JobPosting",
    "Salary",
    "ExperienceRequirement",
    "DegreeRequirement",
    "Skill",
    "Major",
]

RelationType = Literal[
    "HAS_SALARY",
    "HAS_EXPERIENCE",
    "HAS_DEGREE",
    "REQUIRES_SKILL",
    "REQUIRES_MAJOR",
]


@dataclass(frozen=True)
class JobPosting:
    id: str
    title: str
    job_description: str


@dataclass(frozen=True)
class Salary:
    raw: str


@dataclass(frozen=True)
class ExperienceRequirement:
    value: str


@dataclass(frozen=True)
class DegreeRequirement:
    value: str


@dataclass(frozen=True)
class Skill:
    name: str


@dataclass(frozen=True)
class Major:
    name: str


@dataclass(frozen=True)
class Triple:
    head_type: EntityType
    head_id: str
    relation: RelationType
    tail_type: EntityType
    tail_id: str
