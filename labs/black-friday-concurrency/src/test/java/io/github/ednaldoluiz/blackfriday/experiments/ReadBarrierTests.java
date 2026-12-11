package io.github.ednaldoluiz.blackfriday.experiments;

import java.io.DataOutputStream;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.net.SocketTimeoutException;
import java.util.List;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class ReadBarrierTests {
    @Test
    void releasesOnlyAfterTwoArrivalsOnSamePort() throws Exception {
        try (var barrier = new ReadBarrier(List.of(8080, 8080));
             var first = new Socket();
             var workers = Executors.newVirtualThreadPerTaskExecutor()) {
            barrier.start();
            first.connect(new InetSocketAddress("127.0.0.1", barrier.port()), 2_000);
            var output = new DataOutputStream(first.getOutputStream());
            output.writeInt(8080);
            output.writeInt(1);
            output.flush();
            first.setSoTimeout(150);
            assertThrows(SocketTimeoutException.class, () -> first.getInputStream().read());
            var second = workers.submit(() -> ReadBarrier.arrive(barrier.port(), 8080, 1));
            first.setSoTimeout(5_000);
            assertEquals(1, first.getInputStream().read());
            second.get(5, TimeUnit.SECONDS);
            assertEquals(List.of(new ReadBarrier.Arrival(8080, 1), new ReadBarrier.Arrival(8080, 1)),
                    barrier.finish());
        }
    }

    @Test
    void releasesTwoDistinctPorts() throws Exception {
        try (var barrier = new ReadBarrier(List.of(8080, 8081));
             var workers = Executors.newVirtualThreadPerTaskExecutor()) {
            barrier.start();
            var first = workers.submit(() -> ReadBarrier.arrive(barrier.port(), 8080, 1));
            var second = workers.submit(() -> ReadBarrier.arrive(barrier.port(), 8081, 1));
            first.get(5, TimeUnit.SECONDS);
            second.get(5, TimeUnit.SECONDS);
            assertEquals(List.of(8080, 8081),
                    barrier.finish().stream().map(ReadBarrier.Arrival::port).sorted().toList());
        }
    }

    @Test
    void refusesWrongParticipant() throws Exception {
        assertRejected(8080, 1);
    }

    @Test
    void refusesUnexpectedStock() throws Exception {
        assertRejected(8081, 2);
    }

    private void assertRejected(int secondPort, int stock) throws Exception {
        try (var barrier = new ReadBarrier(List.of(8080, 8081));
             var workers = Executors.newVirtualThreadPerTaskExecutor()) {
            barrier.start();
            var first = workers.submit(() -> ReadBarrier.arrive(barrier.port(), 8080, 1));
            var second = workers.submit(() -> ReadBarrier.arrive(barrier.port(), secondPort, stock));
            assertThrows(ExecutionException.class, () -> first.get(5, TimeUnit.SECONDS));
            assertThrows(ExecutionException.class, () -> second.get(5, TimeUnit.SECONDS));
            assertThrows(ExecutionException.class, barrier::finish);
        }
    }

    @Test
    void restrictsControlledPlansAndFixtureModes() {
        assertEquals(List.of(8080, 8081), ControlledInterleavingRun.Plan.from("EXP03").ports());
        assertEquals("none", ControlledInterleavingRun.Plan.from("EXP02").mode());
        assertEquals(List.of(8080), ControlledInterleavingRun.Plan.from("EXP02").ports());
        assertThrows(IllegalArgumentException.class, () -> ControlledServer.validate("transactional", 8080, "barrier", 9000));
        assertThrows(IllegalArgumentException.class, () -> ControlledServer.validate("naive", 8080, "collision", 0));
        assertThrows(IllegalArgumentException.class, () -> ControlledServer.validate("local-lock", 8080, "barrier", 8080));
        assertDoesNotThrow(() -> ControlledServer.validate("conditional", 8080, "collision", 0));
    }
}
