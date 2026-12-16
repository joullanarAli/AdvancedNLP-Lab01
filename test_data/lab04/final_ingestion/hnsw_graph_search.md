# Approximate Nearest Neighbor Search with HNSW

## Overview
Hierarchical Navigable Small World graphs support efficient
approximate nearest neighbor search in high-dimensional spaces.

## Graph Construction
HNSW organizes vectors into multiple graph layers.
Upper layers contain fewer nodes and support coarse navigation.
Lower layers contain more nodes and support detailed exploration.

## Search Procedure
Search begins at an entry point in the highest layer.
The algorithm traverses neighboring nodes to find closer vectors.
It progressively descends through the graph hierarchy.
The bottom layer produces approximate nearest neighbor candidates.

## Configuration Parameters
The M parameter controls graph connectivity.
The efConstruction parameter controls construction-time exploration.
The efSearch parameter controls query-time exploration.
Higher exploration values generally improve recall at additional cost.

## Evaluation
Recall at K measures how many true nearest neighbors are retrieved.
Query latency measures the time required to return candidates.
Index construction time measures preprocessing costs.
Memory consumption depends on vector storage and graph connectivity.

## Applications
HNSW is used in semantic document retrieval.
It supports similarity search in recommendation systems.
It can retrieve candidate passages for retrieval augmented generation.

## Limitations
Approximate search does not guarantee exact nearest neighbors.
Graph construction can require substantial memory.
Performance depends on the dataset and parameter configuration.

## Verification
Control code: LAB04-FINAL-HNSW-02
