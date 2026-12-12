package io.github.ednaldoluiz.blackfriday.experiments;

import io.github.ednaldoluiz.blackfriday.model.Order;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import static io.github.ednaldoluiz.blackfriday.experiments.ConcurrentPurchaseRunner.Outcome.*;
import static org.junit.jupiter.api.Assertions.*;

class ExperimentEvidenceTests {
    @Test
    void allEightPlansMatchTheMatrix() {
        var ids = List.of("EXP01", "EXP02", "EXP03", "EXP04a", "EXP04b", "EXP05a", "EXP05b", "EXP05c");
        var plans = ids.stream().map(ControlledInterleavingRun.Plan::from).toList();
        assertEquals(List.of(1, 1, 2, 2, 1, 2, 2, 1), plans.stream().map(p -> p.ports().size()).toList());
        assertEquals(List.of(2, 2, 2, 2, 1, 2, 100, 1), plans.stream().map(p -> p.attempts()).toList());
        assertEquals(List.of(2, 1, 2, 1, 0, 1, 10, 0), plans.stream().map(p -> p.newOrders()).toList());
        assertEquals(10, plans.get(6).initialStock());
        assertEquals(90, plans.get(6).expectedRejections());
    }

    @Test
    void expectedOversellingIsNotMistakenForConsistency() {
        var plan = ControlledInterleavingRun.Plan.from("EXP01");
        var before = snapshot(1);
        var after = snapshot(0, order("a"), order("b"));
        var run = run("naive", confirmed(1, "a"), confirmed(2, "b"));
        var arrivals = List.of(new ReadBarrier.Arrival(8080, 1), new ReadBarrier.Arrival(8080, 1));
        var e = ExperimentEvidence.evaluate(plan, before, after, run, arrivals, false);
        assertTrue(e.expectedOutcomeMatches());
        assertTrue(e.nonnegativeStock());
        assertFalse(e.noOverselling());
        assertFalse(e.inventoryBalance());
        assertEquals(1, e.oversoldUnits());
    }

    @Test
    void collisionBaselineExcludedAndAtomicityDistinguished() {
        var baseline = order("existing");
        var before = snapshot(1, baseline);
        var failure = new ConcurrentPurchaseRunner.Attempt(1, 8080, TECHNICAL_FAILURE, 500, null, "INTERNAL_ERROR");
        var conditional = ExperimentEvidence.evaluate(ControlledInterleavingRun.Plan.from("EXP04b"),
                before, snapshot(0, baseline), run("conditional", failure), List.of(), true);
        var transactional = ExperimentEvidence.evaluate(ControlledInterleavingRun.Plan.from("EXP05c"),
                before, snapshot(1, baseline), run("transactional", failure), List.of(), true);
        assertTrue(conditional.expectedOutcomeMatches());
        assertFalse(conditional.inventoryBalance());
        assertTrue(transactional.expectedOutcomeMatches());
        assertTrue(transactional.inventoryBalance());
        assertEquals(0, transactional.newOrders());
    }

    @Test
    void unexpectedTechnicalOutcomeAndIdMismatchRemainVisible() {
        var plan = ControlledInterleavingRun.Plan.from("EXP05a");
        var failure = new ConcurrentPurchaseRunner.Attempt(2, 8081, TECHNICAL_FAILURE, 503, null, "SERVICE_UNAVAILABLE");
        var e = ExperimentEvidence.evaluate(plan, snapshot(1), snapshot(0, order("persisted")),
                run("transactional", confirmed(1, "different"), failure), List.of(), false);
        assertTrue(e.inventoryBalance());
        assertFalse(e.confirmedIdsMatch());
        assertFalse(e.expectedOutcomeMatches());
    }

    @Test
    void writesFourCsvFilesAndRefusesOverwrite(@TempDir Path dir) throws Exception {
        var plan = ControlledInterleavingRun.Plan.from("EXP02");
        var before = snapshot(1);
        var after = snapshot(0, order("a"));
        var run = run("local-lock", confirmed(1, "a"),
                new ConcurrentPurchaseRunner.Attempt(2, 8080, OUT_OF_STOCK, 409, null, "OUT_OF_STOCK"));
        var e = ExperimentEvidence.evaluate(plan, before, after, run, List.of(), false);
        assertTrue(e.expectedOutcomeMatches());
        ExperimentEvidence.write(dir, plan, before, after, run, List.of(), e);
        assertEquals(2, Files.readAllLines(dir.resolve("summary.csv")).size());
        assertEquals(3, Files.readAllLines(dir.resolve("attempts.csv")).size());
        assertEquals(2, Files.readAllLines(dir.resolve("orders.csv")).size());
        assertEquals(1, Files.readAllLines(dir.resolve("barrier.csv")).size());
        assertTrue(Files.readString(dir.resolve("summary.csv")).contains("expected_outcome_matches"));
        assertThrows(java.nio.file.FileAlreadyExistsException.class,
                () -> ExperimentEvidence.write(dir, plan, before, after, run, List.of(), e));
        assertEquals("a,\"b,c\",\"d\"\"e\",", ExperimentEvidence.row("a", "b,c", "d\"e", null));
    }

    @Test
    void labelsManagedObservationsAndPreservesDeviation(@TempDir Path dir) throws Exception {
        var plan = ControlledInterleavingRun.Plan.from("EXP05a");
        var before = snapshot(1);
        var after = snapshot(1);
        var run = run("transactional",
                new ConcurrentPurchaseRunner.Attempt(1, 8080, TECHNICAL_FAILURE, 503, null, "SERVICE_UNAVAILABLE"),
                new ConcurrentPurchaseRunner.Attempt(2, 8081, TECHNICAL_FAILURE, 503, null, "SERVICE_UNAVAILABLE"));
        var e = ExperimentEvidence.evaluate(plan, before, after, run, List.of(), false);
        assertTrue(e.inventoryBalance());
        assertFalse(e.expectedOutcomeMatches());
        ExperimentEvidence.write(dir, plan, before, after, run, List.of(), e, "aws-local-jvm");
        assertTrue(Files.readAllLines(dir.resolve("summary.csv")).get(1).contains(",aws-local-jvm,"));
        assertTrue(Files.readAllLines(dir.resolve("summary.csv")).get(1).endsWith(",false"));
    }

    private static Order order(String id) { return new Order(id, ConcurrentPurchaseRunner.PRODUCT, Instant.EPOCH); }
    private static ControlledInterleavingRun.Snapshot snapshot(int stock, Order... orders) {
        return new ControlledInterleavingRun.Snapshot(stock, List.of(orders));
    }
    private static ConcurrentPurchaseRunner.Attempt confirmed(int i, String id) {
        return new ConcurrentPurchaseRunner.Attempt(i, 8080, CONFIRMED, 201, id, "created");
    }
    private static ConcurrentPurchaseRunner.Run run(String strategy, ConcurrentPurchaseRunner.Attempt... attempts) {
        return new ConcurrentPurchaseRunner.Run(strategy, Instant.EPOCH, List.of(attempts));
    }
}
