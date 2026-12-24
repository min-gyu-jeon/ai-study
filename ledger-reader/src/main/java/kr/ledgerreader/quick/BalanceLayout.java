package kr.ledgerreader.quick;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import kr.ledgerreader.ledger.Row;

/** 제목 줄이 없는 장부에서, 잔액 검산이 대부분의 줄에서 맞는 칸 배치가 하나뿐일 때만 그 배치로 읽는다. */
final class BalanceLayout {
    private BalanceLayout() {}

    static List<Row> infer(List<List<Word>> lines, double height) {
        var body = lines.stream().map(line -> line.stream().flatMap(word -> TableLayout.split(word).stream())
                .sorted(Comparator.comparingDouble(Word::left)).toList())
            .filter(line -> line.size() >= 2 && line.stream().anyMatch(word -> number(word) != null)
                && line.stream().noneMatch(word -> word.text().contains("이월"))).toList();
        var dates = body.stream().map(List::getFirst).filter(BalanceLayout::date).toList();
        if (body.size() < 4) {
            return List.of();
        }
        var amounts = body.stream().flatMap(line -> line.stream().skip(date(line.getFirst()) ? 1 : 0))
            .filter(word -> number(word) != null)
            .sorted(Comparator.comparingDouble(Word::right)).toList();
        var groups = new ArrayList<List<Word>>();
        for (Word word : amounts) {
            if (groups.isEmpty() || word.right() - groups.getLast().getFirst().right() > height * 1.25) {
                groups.add(new ArrayList<>());
            }
            groups.getLast().add(word);
        }
        var tracks = groups.stream().filter(group -> group.size() >= 2).toList();
        if (tracks.size() < 2 || tracks.size() > 3) {
            return List.of();
        }
        var context = new LinkedHashMap<String, Word>();
        if (dates.size() >= 2) {
            context.put("date", anchor(dates));
        }
        double firstMoney = tracks.stream().mapToDouble(track -> anchor(track).left()).min().orElseThrow();
        double dateEdge = context.containsKey("date") ? context.get("date").left() + height : Double.NEGATIVE_INFINITY;
        body.stream().flatMap(List::stream)
            .filter(word -> !date(word) && number(word) == null && word.left() > dateEdge && word.left() < firstMoney)
            .min(Comparator.comparingDouble(Word::left)).ifPresent(word -> context.put("item", word));
        if (context.isEmpty()) {
            return List.of();
        }
        double lastMoney = tracks.stream().flatMap(List::stream).mapToDouble(Word::right).max().orElseThrow();
        body.stream().flatMap(List::stream)
            .filter(word -> number(word) == null && word.left() >= lastMoney - height * 0.5)
            .min(Comparator.comparingDouble(Word::left)).ifPresent(word -> context.put("memo", word));

        var layouts = new ArrayList<Map<String, Word>>();
        for (int balance = 0; balance < tracks.size(); balance++) {
            for (int income = 0; income < tracks.size(); income++) {
                if (income == balance) {
                    continue;
                }
                var columns = new LinkedHashMap<>(context);
                columns.put("balance", anchor(tracks.get(balance)));
                Word amount = anchor(tracks.get(income));
                columns.put("income", amount);
                if (tracks.size() == 3) {
                    columns.put("expense", anchor(tracks.get(3 - balance - income)));
                    layouts.add(columns);
                } else {
                    layouts.add(columns);
                    var expenses = new LinkedHashMap<>(columns);
                    expenses.remove("income");
                    expenses.put("expense", amount);
                    layouts.add(expenses);
                    var mixed = tracks.get(income);
                    if (mixed.stream().anyMatch(word -> word.text().startsWith("+"))
                            && mixed.stream().anyMatch(word -> word.text().matches("^[-−–].*"))) {
                        var signed = new LinkedHashMap<>(columns);
                        signed.remove("income");
                        signed.put("amount", amount);
                        layouts.add(signed);
                    }
                }
            }
        }
        List<Row> result = List.of();
        int best = 0;
        boolean tied = false;
        for (var layout : layouts) {
            var placement = new ColumnPlacement(layout, List.of(), height);
            var rows = body.stream().map(line -> TableLayout.row(line, placement)).toList();
            int matches = matches(rows);
            if (matches > best) {
                result = rows;
                best = matches;
                tied = false;
            } else if (matches == best) {
                tied = true;
            }
        }
        return !tied && best >= 3 && best * 3 >= (body.size() - 1) * 2
            ? result.stream().limit(300).toList() : List.of();
    }

    private static boolean date(Word word) {
        String text = word.text();
        return text.matches("[0-9]{1,2}/[0-9]{1,2}") || !TableLayout.restoreSlash(text).equals(text);
    }

    private static Word anchor(List<Word> words) {
        return words.stream().min(Comparator.comparingDouble(Word::left)).orElseThrow();
    }

    private static Long number(Word word) {
        return number(word.text());
    }

    private static Long number(String text) {
        if (!text.matches("[+−–-]?(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]{1,12})")) {
            return null;
        }
        String digits = text.replace(",", "").replace('−', '-').replace('–', '-');
        return digits.length() <= 13 ? Long.parseLong(digits) : null;
    }

    private static int matches(List<Row> rows) {
        Long prior = null;
        int matches = 0;
        for (Row row : rows) {
            Long balance = number(row.balance());
            Long income = number(row.income().isEmpty() ? "0" : row.income());
            Long expense = number(row.expense().isEmpty() ? "0" : row.expense());
            if (prior != null && balance != null && income != null && expense != null
                && income >= 0 && expense >= 0 && (income != 0 || expense != 0)
                && prior + income - expense == balance) {
                matches++;
            }
            prior = balance;
        }
        return matches;
    }
}
