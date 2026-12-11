package io.github.ednaldoluiz.blackfriday.experiments;

import java.io.DataInputStream;
import java.io.DataOutputStream;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.TimeUnit;

/** One-shot, loopback-only barrier shared by test JVMs. */
final class ReadBarrier implements AutoCloseable {
    record Arrival(int port, int observedStock) {}

    private final ServerSocket server;
    private final List<Integer> expectedPorts;
    private final CompletableFuture<List<Arrival>> result = new CompletableFuture<>();
    private Thread worker;

    ReadBarrier(List<Integer> expectedPorts) throws IOException {
        this.expectedPorts = List.copyOf(expectedPorts);
        if (this.expectedPorts.size() != 2) {
            throw new IllegalArgumentException("Exactly two arrivals required");
        }
        server = new ServerSocket();
        server.bind(new InetSocketAddress("127.0.0.1", 0));
        server.setSoTimeout(6_000);
    }

    int port() {
        return server.getLocalPort();
    }

    void start() {
        if (worker != null) {
            throw new IllegalStateException("Barrier already started");
        }
        worker = Thread.ofVirtual().start(this::coordinate);
    }

    private void coordinate() {
        var sockets = new ArrayList<Socket>();
        var arrivals = new ArrayList<Arrival>();
        try {
            for (int i = 0; i < 2; i++) {
                var socket = server.accept();
                sockets.add(socket);
                socket.setSoTimeout(2_000);
                var input = new DataInputStream(socket.getInputStream());
                arrivals.add(new Arrival(input.readInt(), input.readInt()));
            }
            if (!expectedPorts.stream().sorted().toList().equals(
                    arrivals.stream().map(Arrival::port).sorted().toList())
                    || arrivals.stream().anyMatch(a -> a.observedStock() != 1)) {
                throw new IllegalStateException("Unexpected read barrier arrivals: " + arrivals);
            }
            System.out.println("READ_BARRIER all reads completed before either write: " + arrivals);
            for (var socket : sockets) {
                var output = new DataOutputStream(socket.getOutputStream());
                output.writeBoolean(true);
                output.flush();
            }
            result.complete(List.copyOf(arrivals));
        } catch (Exception exception) {
            result.completeExceptionally(exception);
        } finally {
            for (var socket : sockets) {
                try {
                    socket.close();
                } catch (IOException ignored) {
                    // Coordinator outcome has already been recorded.
                }
            }
        }
    }

    List<Arrival> finish() throws Exception {
        return result.get(2, TimeUnit.SECONDS);
    }

    static void arrive(int barrierPort, int applicationPort, int observedStock) {
        try (var socket = new Socket()) {
            socket.connect(new InetSocketAddress("127.0.0.1", barrierPort), 2_000);
            socket.setSoTimeout(10_000);
            var output = new DataOutputStream(socket.getOutputStream());
            output.writeInt(applicationPort);
            output.writeInt(observedStock);
            output.flush();
            if (!new DataInputStream(socket.getInputStream()).readBoolean()) {
                throw new IllegalStateException("Read barrier refused release");
            }
        } catch (IOException exception) {
            throw new IllegalStateException("Read barrier did not release", exception);
        }
    }

    @Override
    public void close() throws Exception {
        server.close();
        if (worker != null) {
            worker.interrupt();
            worker.join(2_000);
            if (worker.isAlive()) {
                throw new IllegalStateException("Read barrier did not terminate");
            }
        }
    }
}
