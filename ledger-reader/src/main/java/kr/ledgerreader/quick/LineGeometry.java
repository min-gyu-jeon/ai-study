package kr.ledgerreader.quick;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;

/** 원근 때문에 줄마다 기울기가 달라도, 가까운 글자들의 기울기를 따라 한 줄씩 묶는다. */
final class LineGeometry {
    private final List<Word> words;
    private final double height;
    private final double middle;
    private final List<Pair> pairs;

    private record Pair(double x, double y, double dx, double dy) {}

    LineGeometry(List<Word> words, double height) {
        this.words = words;
        this.height = Math.max(1, height);
        middle = (words.stream().mapToDouble(Word::centerX).min().orElse(0)
            + words.stream().mapToDouble(Word::centerX).max().orElse(0)) / 2;
        var sorted = words.stream().sorted(Comparator.comparingDouble(Word::centerY)).toList();
        pairs = new ArrayList<>();
        for (int i = 0; i < sorted.size(); i++) {
            Word a = sorted.get(i);
            for (int j = i + 1; j < sorted.size(); j++) {
                Word b = sorted.get(j);
                double dy = b.centerY() - a.centerY();
                if (dy > height * 5) {
                    break;
                }
                double dx = b.centerX() - a.centerX();
                if (Math.abs(dx) >= height * 1.5 && dy <= Math.abs(dx) * 0.22 + height * 0.25) {
                    pairs.add(new Pair((a.centerX() + b.centerX()) / 2 - middle,
                        (a.centerY() + b.centerY()) / 2, dx, dy));
                }
            }
        }
    }

    List<List<Word>> titles(List<Word> titles) {
        var candidates = new ArrayList<List<Word>>();
        for (int step = -22; step <= 22; step++) {
            double slope = step * 0.01;
            candidates.addAll(group(titles, word -> word.centerY() - slope * (word.centerX() - middle), 0.48));
        }
        return candidates.stream().filter(line -> line.size() >= 3).distinct()
            .sorted(Comparator.<List<Word>>comparingInt(List::size).reversed()
                .thenComparingDouble(line -> headerError(line))).toList();
    }

    private double headerError(List<Word> line) {
        return line.stream().mapToDouble(word -> Math.abs(word.centerY() - headerY(line, word.centerX()))).sum();
    }

    double headerY(List<Word> header, double x) {
        double meanX = header.stream().mapToDouble(Word::centerX).average().orElseThrow();
        double meanY = header.stream().mapToDouble(Word::centerY).average().orElseThrow();
        double variance = 0;
        double covariance = 0;
        for (Word word : header) {
            double dx = word.centerX() - meanX;
            variance += dx * dx;
            covariance += dx * (word.centerY() - meanY);
        }
        return meanY + (variance == 0 ? 0 : covariance / variance * (x - meanX));
    }

    List<List<Word>> lines() {
        if (words.isEmpty()) {
            return List.of();
        }
        double start = words.stream().mapToDouble(Word::centerY).min().orElseThrow();
        double end = words.stream().mapToDouble(Word::centerY).max().orElseThrow();
        double band = height * 3;
        double[] slopes = new double[(int) Math.ceil((end - start) / band) + 2];
        for (int i = 0; i < slopes.length; i++) {
            slopes[i] = slope(start + i * band);
        }
        return group(words, word -> {
            double index = (word.centerY() - start) / band;
            int lower = (int) index;
            double slope = slopes[lower] + (index - lower) * (slopes[lower + 1] - slopes[lower]);
            return word.centerY() - slope * (word.centerX() - middle);
        }, 0.50);
    }

    // 가까운 줄에서 관측한 기울기에 더 큰 가중치를 준다.
    private double slope(double y) {
        double best = 0;
        double bestScore = 0;
        for (int step = -22; step <= 22; step++) {
            double slope = step * 0.01;
            double score = -Math.abs(slope) * 0.05;
            for (Pair pair : pairs) {
                double distance = Math.abs(pair.y() - slope * pair.x() - y) / height;
                double residual = Math.abs(pair.dy() - slope * pair.dx()) / height;
                if (distance < 8 && residual < 0.55) {
                    score += (1 - distance / 8) * (1 - residual / 0.55);
                }
            }
            if (score > bestScore) {
                best = slope;
                bestScore = score;
            }
        }
        return best;
    }

    private List<List<Word>> group(List<Word> input, java.util.function.ToDoubleFunction<Word> y, double tolerance) {
        record Positioned(Word word, double y) {}
        var result = new ArrayList<List<Word>>();
        double sum = 0;
        for (var position : input.stream().map(word -> new Positioned(word, y.applyAsDouble(word)))
                .sorted(Comparator.comparingDouble(Positioned::y)).toList()) {
            if (result.isEmpty() || position.y() - sum / result.getLast().size() > height * tolerance) {
                result.add(new ArrayList<>());
                sum = 0;
            }
            result.getLast().add(position.word());
            sum += position.y();
        }
        return result;
    }
}
