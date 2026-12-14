//! Deterministic dependency planning for the parametric engine (ADR 0046).

use std::collections::{BTreeMap, BTreeSet, VecDeque};
use std::error::Error;
use std::fmt;

/// Opaque identifier for one node in a dependency graph.
#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd)]
pub struct DependencyNode(u64);

impl DependencyNode {
    /// Creates an identifier. The owner of a graph defines what its numbers mean.
    pub const fn new(value: u64) -> Self {
        Self(value)
    }

    /// The identifier's numeric value.
    pub const fn value(self) -> u64 {
        self.0
    }
}

/// Why a dependency graph operation could not be planned.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum DependencyGraphError {
    /// An edge or regeneration request named a node not in the graph.
    UnknownNode(DependencyNode),
    /// A node cannot depend on itself.
    SelfDependency(DependencyNode),
    /// An edge would make the graph cyclic.
    Cycle {
        /// The source node whose change would cause regeneration.
        prerequisite: DependencyNode,
        /// The node that depends on the prerequisite.
        dependent: DependencyNode,
    },
}

impl fmt::Display for DependencyGraphError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::UnknownNode(node) => write!(f, "unknown dependency node {}", node.value()),
            Self::SelfDependency(node) => {
                write!(
                    f,
                    "dependency node {} cannot depend on itself",
                    node.value()
                )
            }
            Self::Cycle {
                prerequisite,
                dependent,
            } => write!(
                f,
                "dependency from {} to {} would create a cycle",
                prerequisite.value(),
                dependent.value()
            ),
        }
    }
}

impl Error for DependencyGraphError {}

/// A directed acyclic graph used to plan which parametric objects to regenerate.
///
/// An edge from `prerequisite` to `dependent` means that the dependent must be
/// regenerated after its prerequisite changes. The graph contains no evaluators
/// and does not mutate a CAD document.
///
/// Besides the edges both ways, it keeps a topological rank for each node,
/// every edge going from a lower rank to a higher one (Pearce and Kelly's
/// dynamic topological order). An edge that keeps that order cannot close a
/// cycle and is taken without a search; one that does not is searched for
/// only among the nodes ranked between its ends, which are then reordered.
/// Removing a node touches only its own edges. Without the ranks and the
/// edges backwards, removing a tenth of 100,000 nodes took 6.5 s and a
/// chain of 20,000 built from its end 26 s (2026-12-11).
#[derive(Clone, Debug, Default)]
pub struct DependencyGraph {
    dependents: BTreeMap<DependencyNode, BTreeSet<DependencyNode>>,
    prerequisites: BTreeMap<DependencyNode, BTreeSet<DependencyNode>>,
    rank: BTreeMap<DependencyNode, u64>,
    next_rank: u64,
}

/// Two graphs are equal when they hold the same nodes and edges, whatever
/// order they were built in.
impl PartialEq for DependencyGraph {
    fn eq(&self, other: &Self) -> bool {
        self.dependents == other.dependents
    }
}

impl Eq for DependencyGraph {}

impl DependencyGraph {
    /// Adds a node. Adding an existing node is a no-op.
    pub fn add_node(&mut self, node: DependencyNode) {
        if self.dependents.contains_key(&node) {
            return;
        }
        self.dependents.insert(node, BTreeSet::new());
        self.prerequisites.insert(node, BTreeSet::new());
        self.rank.insert(node, self.next_rank);
        self.next_rank += 1;
    }

    /// Removes a node and every edge to or from it. Returns whether it existed.
    pub fn remove_node(&mut self, node: DependencyNode) -> bool {
        let Some(dependents) = self.dependents.remove(&node) else {
            return false;
        };
        let prerequisites = self.prerequisites.remove(&node).unwrap_or_default();
        for dependent in dependents {
            if let Some(incoming) = self.prerequisites.get_mut(&dependent) {
                incoming.remove(&node);
            }
        }
        for prerequisite in prerequisites {
            if let Some(outgoing) = self.dependents.get_mut(&prerequisite) {
                outgoing.remove(&node);
            }
        }
        self.rank.remove(&node);
        true
    }

    /// Adds an edge from `prerequisite` to `dependent`.
    ///
    /// The operation is atomic: if either endpoint is unknown, the edge is a
    /// self-dependency, or it would create a cycle, the graph is unchanged.
    pub fn add_dependency(
        &mut self,
        prerequisite: DependencyNode,
        dependent: DependencyNode,
    ) -> Result<(), DependencyGraphError> {
        if !self.dependents.contains_key(&prerequisite) {
            return Err(DependencyGraphError::UnknownNode(prerequisite));
        }
        if !self.dependents.contains_key(&dependent) {
            return Err(DependencyGraphError::UnknownNode(dependent));
        }
        if prerequisite == dependent {
            return Err(DependencyGraphError::SelfDependency(prerequisite));
        }
        if self
            .dependents
            .get(&prerequisite)
            .is_some_and(|nodes| nodes.contains(&dependent))
        {
            return Ok(());
        }
        let (low, high) = (self.rank[&dependent], self.rank[&prerequisite]);
        if high > low {
            // Against the order: what the dependent leads to, ranked no
            // higher than the prerequisite, and what leads to the
            // prerequisite, ranked no lower than the dependent.
            let Some(forward) = self.reached(dependent, high, prerequisite) else {
                return Err(DependencyGraphError::Cycle {
                    prerequisite,
                    dependent,
                });
            };
            let backward = self.reaching(prerequisite, low);
            self.reorder(backward, forward);
        }
        self.dependents
            .get_mut(&prerequisite)
            .expect("validated dependency node")
            .insert(dependent);
        self.prerequisites
            .get_mut(&dependent)
            .expect("validated dependency node")
            .insert(prerequisite);
        Ok(())
    }

    /// Removes an edge. Returns whether the edge existed.
    pub fn remove_dependency(
        &mut self,
        prerequisite: DependencyNode,
        dependent: DependencyNode,
    ) -> bool {
        let removed = self
            .dependents
            .get_mut(&prerequisite)
            .is_some_and(|nodes| nodes.remove(&dependent));
        if removed && let Some(incoming) = self.prerequisites.get_mut(&dependent) {
            incoming.remove(&prerequisite);
        }
        removed
    }

    /// Plans affected dependents in deterministic regeneration order.
    ///
    /// The changed nodes are validated and excluded from the returned plan.
    /// If multiple ready nodes can be regenerated, the lowest identifier comes
    /// first. Unknown changed nodes return an error without changing the graph.
    pub fn regeneration_order(
        &self,
        changed: impl IntoIterator<Item = DependencyNode>,
    ) -> Result<Vec<DependencyNode>, DependencyGraphError> {
        self.regeneration_order_with(changed, [])
    }

    /// As [`Self::regeneration_order`], but the `stale` nodes, changed
    /// themselves, are planned too: a dependent edited directly still
    /// follows what it depends on.
    pub fn regeneration_order_with(
        &self,
        changed: impl IntoIterator<Item = DependencyNode>,
        stale: impl IntoIterator<Item = DependencyNode>,
    ) -> Result<Vec<DependencyNode>, DependencyGraphError> {
        let stale: BTreeSet<_> = stale.into_iter().collect();
        let changed: BTreeSet<_> = changed.into_iter().chain(stale.iter().copied()).collect();
        for node in &changed {
            if !self.dependents.contains_key(node) {
                return Err(DependencyGraphError::UnknownNode(*node));
            }
        }

        let mut affected = stale.clone();
        let mut pending: VecDeque<_> = changed.iter().copied().collect();
        while let Some(node) = pending.pop_front() {
            if let Some(dependents) = self.dependents.get(&node) {
                for dependent in dependents {
                    let planned = !changed.contains(dependent) || stale.contains(dependent);
                    if planned && affected.insert(*dependent) {
                        pending.push_back(*dependent);
                    }
                }
            }
        }

        let mut indegree: BTreeMap<_, usize> = affected.iter().map(|node| (*node, 0)).collect();
        for prerequisite in &affected {
            if let Some(dependents) = self.dependents.get(prerequisite) {
                for dependent in dependents.intersection(&affected) {
                    *indegree
                        .get_mut(dependent)
                        .expect("affected dependent has an indegree") += 1;
                }
            }
        }

        let mut ready: BTreeSet<_> = indegree
            .iter()
            .filter_map(|(node, degree)| (*degree == 0).then_some(*node))
            .collect();
        let mut order = Vec::with_capacity(affected.len());
        while let Some(node) = ready.pop_first() {
            order.push(node);
            if let Some(dependents) = self.dependents.get(&node) {
                for dependent in dependents.intersection(&affected) {
                    let degree = indegree
                        .get_mut(dependent)
                        .expect("affected dependent has an indegree");
                    *degree -= 1;
                    if *degree == 0 {
                        ready.insert(*dependent);
                    }
                }
            }
        }

        debug_assert_eq!(order.len(), affected.len());
        Ok(order)
    }

    /// Whether the graph contains a node.
    pub fn contains_node(&self, node: DependencyNode) -> bool {
        self.dependents.contains_key(&node)
    }

    /// Number of nodes in the graph.
    pub fn node_count(&self) -> usize {
        self.dependents.len()
    }

    /// The nodes `start` leads to, itself included, ranked no higher than
    /// `bound`; `None` when `target` is among them, which the new edge would
    /// close a cycle through.
    fn reached(
        &self,
        start: DependencyNode,
        bound: u64,
        target: DependencyNode,
    ) -> Option<Vec<DependencyNode>> {
        let mut seen = BTreeSet::from([start]);
        let mut pending = vec![start];
        while let Some(node) = pending.pop() {
            for &next in &self.dependents[&node] {
                if next == target {
                    return None;
                }
                if self.rank[&next] <= bound && seen.insert(next) {
                    pending.push(next);
                }
            }
        }
        Some(seen.into_iter().collect())
    }

    /// The nodes leading to `start`, itself included, ranked no lower than
    /// `bound`.
    fn reaching(&self, start: DependencyNode, bound: u64) -> Vec<DependencyNode> {
        let mut seen = BTreeSet::from([start]);
        let mut pending = vec![start];
        while let Some(node) = pending.pop() {
            for &next in &self.prerequisites[&node] {
                if self.rank[&next] >= bound && seen.insert(next) {
                    pending.push(next);
                }
            }
        }
        seen.into_iter().collect()
    }

    /// Gives the ranks the two sets hold, lowest first, to the nodes
    /// leading to the prerequisite and then to those the dependent leads
    /// to, each set in its own order: the new edge then goes up the order.
    fn reorder(&mut self, backward: Vec<DependencyNode>, forward: Vec<DependencyNode>) {
        let by_rank = |nodes: Vec<DependencyNode>, rank: &BTreeMap<DependencyNode, u64>| {
            let mut ranked: Vec<_> = nodes.into_iter().map(|n| (rank[&n], n)).collect();
            ranked.sort_unstable();
            ranked
        };
        let backward = by_rank(backward, &self.rank);
        let forward = by_rank(forward, &self.rank);
        let mut pool: Vec<u64> = backward.iter().chain(&forward).map(|&(r, _)| r).collect();
        pool.sort_unstable();
        for (&(_, node), rank) in backward.iter().chain(&forward).zip(pool) {
            self.rank.insert(node, rank);
        }
    }
}

#[cfg(test)]
mod tests {
    use std::collections::{BTreeMap, BTreeSet};

    use super::{DependencyGraph, DependencyGraphError, DependencyNode};

    fn node(value: u64) -> DependencyNode {
        DependencyNode::new(value)
    }

    #[test]
    fn plans_affected_nodes_in_stable_topological_order() {
        let mut graph = DependencyGraph::default();
        for value in 1..=5 {
            graph.add_node(node(value));
        }
        graph.add_dependency(node(1), node(3)).unwrap();
        graph.add_dependency(node(1), node(2)).unwrap();
        graph.add_dependency(node(2), node(4)).unwrap();
        graph.add_dependency(node(3), node(4)).unwrap();
        graph.add_dependency(node(4), node(5)).unwrap();

        assert_eq!(
            graph.regeneration_order([node(1)]).unwrap(),
            [node(2), node(3), node(4), node(5)]
        );
        assert_eq!(
            graph.regeneration_order([node(2)]).unwrap(),
            [node(4), node(5)]
        );
        assert!(graph.regeneration_order([]).unwrap().is_empty());
    }

    #[test]
    fn plans_stale_nodes_changed_themselves_in_order() {
        let mut graph = DependencyGraph::default();
        for value in 1..=4 {
            graph.add_node(node(value));
        }
        graph.add_dependency(node(1), node(2)).unwrap();
        graph.add_dependency(node(2), node(3)).unwrap();
        graph.add_dependency(node(1), node(4)).unwrap();

        // 1 and 2 changed, 2 is stale: 2 before its dependent 3; 4 too.
        assert_eq!(
            graph
                .regeneration_order_with([node(1), node(2)], [node(2)])
                .unwrap(),
            [node(2), node(3), node(4)]
        );
        // 3 changed alone and stale: only itself.
        assert_eq!(
            graph.regeneration_order_with([], [node(3)]).unwrap(),
            [node(3)]
        );
        assert_eq!(
            graph.regeneration_order_with([], [node(9)]),
            Err(DependencyGraphError::UnknownNode(node(9)))
        );
    }

    #[test]
    fn rejects_cycles_without_changing_the_graph() {
        let mut graph = DependencyGraph::default();
        for value in 1..=3 {
            graph.add_node(node(value));
        }
        graph.add_dependency(node(1), node(2)).unwrap();
        graph.add_dependency(node(2), node(3)).unwrap();
        let before = graph.clone();

        assert_eq!(
            graph.add_dependency(node(3), node(1)),
            Err(DependencyGraphError::Cycle {
                prerequisite: node(3),
                dependent: node(1),
            })
        );
        assert_eq!(graph, before);
    }

    #[test]
    fn rejects_unknown_and_self_dependencies_without_mutation() {
        let mut graph = DependencyGraph::default();
        graph.add_node(node(1));
        let before = graph.clone();

        assert_eq!(
            graph.add_dependency(node(1), node(2)),
            Err(DependencyGraphError::UnknownNode(node(2)))
        );
        assert_eq!(
            graph.add_dependency(node(1), node(1)),
            Err(DependencyGraphError::SelfDependency(node(1)))
        );
        assert_eq!(
            graph.regeneration_order([node(2)]),
            Err(DependencyGraphError::UnknownNode(node(2)))
        );
        assert_eq!(graph, before);
    }

    /// The graph as it was first written: every edge searched in full for a
    /// cycle, every node scanned on a removal. What the ranked graph must
    /// answer, operation by operation.
    #[derive(Default)]
    struct Plain {
        dependents: BTreeMap<DependencyNode, BTreeSet<DependencyNode>>,
    }

    impl Plain {
        fn add_dependency(
            &mut self,
            prerequisite: DependencyNode,
            dependent: DependencyNode,
        ) -> Result<(), DependencyGraphError> {
            if !self.dependents.contains_key(&prerequisite) {
                return Err(DependencyGraphError::UnknownNode(prerequisite));
            }
            if !self.dependents.contains_key(&dependent) {
                return Err(DependencyGraphError::UnknownNode(dependent));
            }
            if prerequisite == dependent {
                return Err(DependencyGraphError::SelfDependency(prerequisite));
            }
            let mut seen = BTreeSet::new();
            let mut pending = vec![dependent];
            while let Some(node) = pending.pop() {
                if node == prerequisite {
                    return Err(DependencyGraphError::Cycle {
                        prerequisite,
                        dependent,
                    });
                }
                if seen.insert(node) {
                    pending.extend(self.dependents[&node].iter().copied());
                }
            }
            self.dependents
                .get_mut(&prerequisite)
                .unwrap()
                .insert(dependent);
            Ok(())
        }
    }

    #[test]
    fn the_ranked_graph_answers_as_the_plain_one() {
        // A fixed pseudo-random run of every operation over 40 nodes.
        let mut state = 0x9E37_79B9_7F4A_7C15_u64;
        let mut next = move |n: u64| {
            state ^= state << 13;
            state ^= state >> 7;
            state ^= state << 17;
            state % n
        };
        let mut graph = DependencyGraph::default();
        let mut plain = Plain::default();
        for step in 0..20_000 {
            let (a, b) = (node(next(40)), node(next(40)));
            match next(10) {
                0 => {
                    graph.add_node(a);
                    plain.dependents.entry(a).or_default();
                }
                1 => {
                    let existed = plain.dependents.remove(&a).is_some();
                    for outgoing in plain.dependents.values_mut() {
                        outgoing.remove(&a);
                    }
                    assert_eq!(graph.remove_node(a), existed, "step {step}");
                }
                2 | 3 => {
                    let existed = plain.dependents.get_mut(&a).is_some_and(|d| d.remove(&b));
                    assert_eq!(graph.remove_dependency(a, b), existed, "step {step}");
                }
                _ => {
                    let expected = plain.add_dependency(a, b);
                    assert_eq!(graph.add_dependency(a, b), expected, "step {step}");
                }
            }
            assert_eq!(graph.dependents, plain.dependents, "step {step}");
            // Every edge goes up the order, and the edges backwards match.
            for (prerequisite, dependents) in &graph.dependents {
                for dependent in dependents {
                    assert!(
                        graph.rank[prerequisite] < graph.rank[dependent],
                        "step {step}"
                    );
                    assert!(graph.prerequisites[dependent].contains(prerequisite));
                }
            }
            let backwards: usize = graph.prerequisites.values().map(BTreeSet::len).sum();
            let forwards: usize = graph.dependents.values().map(BTreeSet::len).sum();
            assert_eq!(backwards, forwards, "step {step}");
            if step % 50 == 0 && graph.contains_node(a) {
                let order = graph.regeneration_order([a]).unwrap();
                // Each node planned after every planned node it depends on.
                for (i, n) in order.iter().enumerate() {
                    for earlier in &order[i + 1..] {
                        assert!(!graph.dependents[earlier].contains(n), "step {step}");
                    }
                }
            }
        }
    }

    #[test]
    fn a_chain_built_from_its_end_and_a_wide_fan_removed() {
        // Each the case that took seconds before the ranks (2026-12-11).
        let mut chain = DependencyGraph::default();
        for value in 0..20_000 {
            chain.add_node(node(value));
        }
        for value in (0..19_999).rev() {
            chain.add_dependency(node(value), node(value + 1)).unwrap();
        }
        assert_eq!(chain.regeneration_order([node(0)]).unwrap().len(), 19_999);
        assert!(matches!(
            chain.add_dependency(node(19_999), node(0)),
            Err(DependencyGraphError::Cycle { .. })
        ));

        let mut fan = DependencyGraph::default();
        for value in 0..100_000 {
            fan.add_node(node(value));
        }
        for value in 1..100_000 {
            fan.add_dependency(node(0), node(value)).unwrap();
        }
        for value in 90_000..100_000 {
            assert!(fan.remove_node(node(value)));
        }
        assert_eq!(fan.regeneration_order([node(0)]).unwrap().len(), 89_999);
    }

    #[test]
    fn graphs_alike_are_equal_whatever_their_order() {
        let mut one = DependencyGraph::default();
        let mut other = DependencyGraph::default();
        for value in [1, 2, 3] {
            one.add_node(node(value));
        }
        for value in [3, 2, 1] {
            other.add_node(node(value));
        }
        one.add_dependency(node(2), node(1)).unwrap();
        other.add_dependency(node(2), node(1)).unwrap();
        assert_eq!(one, other);
    }

    #[test]
    fn removing_a_node_removes_its_incoming_and_outgoing_edges() {
        let mut graph = DependencyGraph::default();
        for value in 1..=3 {
            graph.add_node(node(value));
        }
        graph.add_dependency(node(1), node(2)).unwrap();
        graph.add_dependency(node(2), node(3)).unwrap();

        assert!(graph.remove_node(node(2)));
        assert!(!graph.contains_node(node(2)));
        assert_eq!(graph.regeneration_order([node(1)]).unwrap(), []);
        assert!(!graph.remove_node(node(2)));
    }
}
