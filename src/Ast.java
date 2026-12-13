import com.sun.source.tree.*;
import com.sun.source.util.*;
import java.io.*;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.util.*;
import javax.lang.model.element.Modifier;
import javax.tools.*;

/** Read UTF-8 Java source over a framed pipe. Emit javac spans, never compile or run it. */
public class Ast extends TreeScanner<Void, Void> {
    private final CompilationUnitTree unit;
    private final SourcePositions positions;
    private final StringBuilder lines = new StringBuilder();
    private int nextGroup;

    Ast(CompilationUnitTree unit, SourcePositions positions) {
        this.unit = unit;
        this.positions = positions;
    }

    private int start(Tree t) { return (int) positions.getStartPosition(unit, t); }
    private int end(Tree t) { return (int) positions.getEndPosition(unit, t); }

    private void emit(String kind, int group, Tree t) {
        if (start(t) < 0 || end(t) <= start(t)) return;
        lines.append(kind).append('\t').append(group).append('\t')
             .append(start(t)).append('\t').append(end(t)).append('\n');
    }

    private void group(String kind, List<? extends Tree> nodes) {
        int id = nextGroup++;
        for (Tree node : nodes) emit(kind, id, node);
    }

    @Override public Void visitCompilationUnit(CompilationUnitTree tree, Void p) {
        group("import", tree.getImports());
        return super.visitCompilationUnit(tree, p);
    }

    @Override public Void visitClass(ClassTree tree, Void p) {
        group("method", tree.getMembers().stream().filter(t -> t instanceof MethodTree).toList());
        return super.visitClass(tree, p);
    }

    @Override public Void visitBlock(BlockTree tree, Void p) {
        group("stmt", tree.getStatements());
        // Only the initializer is editable in a local String declaration.
        // Never expose the surrounding statement or verification code as a rewrite.
        for (StatementTree s : tree.getStatements()) {
            if (s instanceof VariableTree v && v.getType() != null &&
                v.getType().toString().equals("String") && v.getInitializer() != null)
                emit("text", -1, v.getInitializer());
        }
        return super.visitBlock(tree, p);
    }

    @Override public Void visitMethod(MethodTree tree, Void p) {
        if (tree.getBody() != null) new Flow().write(tree);
        return super.visitMethod(tree, p);
    }

    @Override public Void visitNewArray(NewArrayTree tree, Void p) {
        if (tree.getInitializers() != null) group("array", tree.getInitializers());
        return super.visitNewArray(tree, p);
    }

    @Override public Void visitIf(IfTree tree, Void p) {
        int id = nextGroup++;
        emit("if", id, tree);
        emit("branch", id, tree.getThenStatement());
        if (tree.getElseStatement() != null)
            emit("branch", id, tree.getElseStatement());
        return super.visitIf(tree, p);
    }

    @Override public Void visitBinary(BinaryTree tree, Void p) {
        emit("expr", -1, tree);
        return super.visitBinary(tree, p);
    }

    @Override public Void visitLiteral(LiteralTree tree, Void p) {
        if (tree.getKind() == Tree.Kind.INT_LITERAL) emit("int", -1, tree);
        return super.visitLiteral(tree, p);
    }

    @Override public Void visitEnhancedForLoop(EnhancedForLoopTree loop, Void p) {
        // After materializing a concrete input, a loop may just repeat one call.
        StatementTree body = loop.getStatement();
        if (body instanceof BlockTree block && block.getStatements().size() == 1)
            body = block.getStatements().get(0);
        if (body instanceof ExpressionStatementTree stmt &&
            stmt.getExpression() instanceof MethodInvocationTree) {
            class Reads extends TreeScanner<Void, Void> {
                boolean used;
                @Override public Void visitIdentifier(IdentifierTree id, Void p) {
                    if (id.getName().equals(loop.getVariable().getName())) used = true;
                    return null;
                }
            }
            Reads reads = new Reads();
            reads.scan(body, null);
            if (!reads.used) {
                int group = nextGroup++;
                emit("foreach", group, loop);
                emit("body", group, body);
            }
        }
        return super.visitEnhancedForLoop(loop, p);
    }

    /** A separate stream for local static helpers. Keep source menu IDs stable.
     * Only encode return trees, initialized locals and conditionals. A null child
     * prevents specialization on that path. References for liveness are broader.
     */
    private final class Helpers extends TreeScanner<Void, String> {
        final Map<String, MethodTree> targets = new LinkedHashMap<>();
        final Map<String, MethodTree> stringHelpers = new HashMap<>();
        final Set<String> fields = new HashSet<>();
        String owner;
        Set<String> inputs = Set.of();

        boolean integer(Tree type) {
            return type != null && type.toString().equals("int");
        }

        void write() {
            if (unit.getTypeDecls().size() != 1 ||
                !(unit.getTypeDecls().get(0) instanceof ClassTree cls) ||
                cls.getKind() != Tree.Kind.CLASS) return;
            owner = cls.getSimpleName().toString();
            Set<String> names = new HashSet<>();
            for (Tree member : cls.getMembers()) {
                if (member instanceof VariableTree f) fields.add(f.getName().toString());
                if (!(member instanceof MethodTree m)) continue;
                String name = m.getName().toString();
                if (!names.add(name)) {
                    targets.remove(name);
                    stringHelpers.remove(name);
                    continue;
                }
                var flags = m.getModifiers().getFlags();
                if (flags.contains(Modifier.PRIVATE) && flags.contains(Modifier.STATIC) &&
                    m.getParameters().stream().anyMatch(v -> v.getType().toString().equals("String")))
                    stringHelpers.put(name, m);
                if (flags.contains(Modifier.STATIC) && !flags.contains(Modifier.SYNCHRONIZED) &&
                    integer(m.getReturnType()) && m.getBody() != null &&
                    m.getParameters().stream().allMatch(v -> integer(v.getType())))
                    targets.put(name, m);
            }
            if (targets.isEmpty() && stringHelpers.isEmpty()) return;
            // A nested class can change the meaning of an unqualified call.
            class Classes extends TreeScanner<Void, Void> {
                int count;
                @Override public Void visitClass(ClassTree t, Void p) {
                    count++;
                    return super.visitClass(t, p);
                }
            }
            Classes classes = new Classes();
            classes.scan(cls, null);
            if (classes.count != 1) return;
            for (var entry : targets.entrySet()) {
                MethodTree m = entry.getValue();
                if (!m.getModifiers().getFlags().contains(Modifier.PRIVATE)) edge("", entry.getKey());
                var params = m.getParameters().stream().map(v -> v.getName().toString()).toList();
                lines.append("helper\t").append(entry.getKey()).append('\t')
                     .append(start(m)).append('\t').append(end(m)).append('\t')
                     .append(String.join(",", params)).append('\t').append(body(m.getBody())).append('\n');
            }
            scan(cls, "");
        }

        String body(StatementTree stmt) {
            if (stmt instanceof ReturnTree r) return expr(r.getExpression());
            if (stmt instanceof IfTree branch && branch.getElseStatement() != null)
                return "[\"if\"," + expr(branch.getCondition()) + "," +
                       body(branch.getThenStatement()) + "," + body(branch.getElseStatement()) + "]";
            if (!(stmt instanceof BlockTree block)) return null;
            var statements = block.getStatements();
            if (statements.isEmpty() || statements.size() > 64) return null;
            String result = body(statements.get(statements.size() - 1));
            for (int i = statements.size() - 2; i >= 0; i--) {
                StatementTree s = statements.get(i);
                if (s instanceof VariableTree v && integer(v.getType()) && v.getInitializer() != null)
                    result = "[\"let\",\"" + v.getName() + "\"," + expr(v.getInitializer()) + "," + result + "]";
                else if (s instanceof IfTree b && b.getElseStatement() == null)
                    result = "[\"if\"," + expr(b.getCondition()) + "," + body(b.getThenStatement()) + "," + result + "]";
                else return null;
            }
            return result;
        }

        String expr(ExpressionTree e) {
            if (e instanceof ParenthesizedTree p) return expr(p.getExpression());
            if (e instanceof LiteralTree v && v.getValue() instanceof Integer n) return n.toString();
            if (e instanceof IdentifierTree v) return "\"" + v.getName() + "\"";
            if (e instanceof UnaryTree u && e.getKind() == Tree.Kind.UNARY_MINUS)
                return "[\"MINUS\",0," + expr(u.getExpression()) + "]";
            if (e instanceof BinaryTree b)
                return "[\"" + e.getKind() + "\"," + expr(b.getLeftOperand()) + "," +
                       expr(b.getRightOperand()) + "]";
            if (e instanceof ConditionalExpressionTree t)
                return "[\"if\"," + expr(t.getCondition()) + "," + expr(t.getTrueExpression()) +
                       "," + expr(t.getFalseExpression()) + "]";
            if (e instanceof MethodInvocationTree call) {
                ExpressionTree select = call.getMethodSelect();
                String name;
                if (select instanceof IdentifierTree id) name = id.getName().toString();
                else if (select instanceof MemberSelectTree s && s.getExpression() instanceof IdentifierTree id &&
                         id.getName().contentEquals(owner)) name = s.getIdentifier().toString();
                else return null;
                if (!targets.containsKey(name)) return null;
                var out = new StringBuilder("[\"call\",\"").append(name).append("\"");
                for (var arg : call.getArguments()) out.append(',').append(expr(arg));
                return out.append(']').toString();
            }
            return null;
        }

        @Override public Void visitMethod(MethodTree m, String ignored) {
            // Restrict symbolic call-site inputs to declared primitive ints.
            Set<String> ints = new TreeSet<>();
            Set<String> seen = new HashSet<>(fields);
            new TreeScanner<Void, Void>() {
                @Override public Void visitVariable(VariableTree v, Void p) {
                    String name = v.getName().toString();
                    if (seen.add(name) && integer(v.getType())) ints.add(name);
                    else ints.remove(name);
                    return super.visitVariable(v, p);
                }
            }.scan(m, null);
            inputs = ints;
            String name = m.getName().toString();
            super.visitMethod(m, targets.containsKey(name) ? name : "");
            inputs = Set.of();
            return null;
        }

        // Limit synthesis to plain data concatenations, never calls or updates.
        boolean simple(ExpressionTree expr) {
            if (expr instanceof BinaryTree b && b.getKind() == Tree.Kind.PLUS)
                return simple(b.getLeftOperand()) && simple(b.getRightOperand());
            return expr instanceof IdentifierTree || expr instanceof LiteralTree;
        }

        void arguments(MethodTree helper, MethodInvocationTree call) {
            if (helper == null || helper.getParameters().size() != call.getArguments().size()) return;
            for (int i = 0; i < call.getArguments().size(); i++) {
                ExpressionTree arg = call.getArguments().get(i);
                if (helper.getParameters().get(i).getType().toString().equals("String") &&
                    arg.getKind() == Tree.Kind.PLUS && simple(arg))
                    emit("argument", -1, arg);
            }
        }

        void edge(String from, String to) {
            if (targets.containsKey(to))
                lines.append("edge\t").append(from).append('\t').append(to).append('\n');
        }

        @Override public Void visitMemberReference(MemberReferenceTree ref, String from) {
            edge(from, ref.getName().toString());
            return super.visitMemberReference(ref, from);
        }

        @Override public Void visitMethodInvocation(MethodInvocationTree call, String from) {
            var select = call.getMethodSelect();
            if (select instanceof MemberSelectTree s) edge(from, s.getIdentifier().toString());
            else if (select instanceof IdentifierTree id) {
                String name = id.getName().toString();
                edge(from, name);
                arguments(stringHelpers.get(name), call);
            }
            String code = expr(call);
            if (code != null && start(call) >= 0 && end(call) > start(call))
                lines.append("site\t").append(start(call)).append('\t').append(end(call))
                     .append('\t').append(String.join(",", inputs)).append('\t').append(code).append('\n');
            return super.visitMethodInvocation(call, from);
        }
    }

    /** A statement-level intraprocedural CFG. Node zero is the common exit.
     * Build backwards, passing normal, break and continue targets explicitly.
     * Skip the whole method when a construct needs edges we cannot model.
     */
    private final class Flow {
        final List<Point> points = new ArrayList<>();
        final Set<String> locals = new HashSet<>();
        boolean supported = true;

        final class Point extends TreeScanner<Void, Void> {
            final int id = points.size();
            final Tree span;
            final int parent;
            final boolean removable;
            final Set<String> reads = new TreeSet<>();
            final Set<String> tags = new TreeSet<>();
            String def = "", copy = "";
            int[] successors;

            Point(Tree span, int parent, boolean removable, int next) {
                this.span = span;
                this.parent = parent;
                this.removable = removable;
                successors = new int[] { next };
                points.add(this);
            }

            void assign(String name, ExpressionTree value) {
                def = name;
                if (value instanceof IdentifierTree v) copy = v.getName().toString();
                if (value instanceof NewClassTree || value instanceof NewArrayTree)
                    tags.add("alloc");
                scan(value, null);
            }

            void describe(StatementTree stmt) {
                if (stmt instanceof VariableTree var) {
                    tags.add("decl");
                    String name = var.getName().toString();
                    if (!locals.add(name)) supported = false;
                    assign(name, var.getInitializer());
                } else if (stmt instanceof ExpressionStatementTree es) {
                    ExpressionTree exp = es.getExpression();
                    if (exp instanceof AssignmentTree a && a.getVariable() instanceof IdentifierTree v) {
                        assign(v.getName().toString(), a.getExpression());
                    } else {
                        if (exp instanceof CompoundAssignmentTree a && a.getVariable() instanceof IdentifierTree v)
                            def = v.getName().toString();
                        if (exp instanceof UnaryTree u && u.getExpression() instanceof IdentifierTree v)
                            def = v.getName().toString();
                        if (exp instanceof MethodInvocationTree) tags.add("call");
                        scan(exp, null);
                    }
                } else {
                    scan(stmt, null);
                }
            }

            @Override public Void visitIdentifier(IdentifierTree t, Void unused) {
                reads.add(t.getName().toString());
                return null;
            }

            @Override public Void visitMethodInvocation(MethodInvocationTree call, Void unused) {
                tags.add("effect");
                ExpressionTree target = call.getMethodSelect();
                String name = target instanceof MemberSelectTree m
                        ? m.getIdentifier().toString() : target.toString();
                if (name.startsWith("assert") || name.startsWith("verify") ||
                    name.startsWith("check") || Set.of("fail", "test", "testSign", "reach").contains(name))
                    tags.add("root");
                if (target instanceof MemberSelectTree m) scan(m.getExpression(), null);
                return scan(call.getArguments(), null);
            }

            @Override public Void visitAssignment(AssignmentTree a, Void unused) {
                tags.add("effect");
                return super.visitAssignment(a, unused);
            }

            @Override public Void visitCompoundAssignment(CompoundAssignmentTree a, Void unused) {
                if (!(a.getVariable() instanceof IdentifierTree)) tags.add("effect");
                return super.visitCompoundAssignment(a, unused);
            }

            @Override public Void visitUnary(UnaryTree u, Void unused) {
                switch (u.getKind()) {
                    case PREFIX_INCREMENT, PREFIX_DECREMENT, POSTFIX_INCREMENT, POSTFIX_DECREMENT ->
                        tags.add("effect");
                    default -> { }
                }
                return super.visitUnary(u, unused);
            }

            @Override public Void visitClass(ClassTree t, Void p) { supported = false; return null; }
            @Override public Void visitLambdaExpression(LambdaExpressionTree t, Void p) { supported = false; return null; }
            @Override public Void visitSwitchExpression(SwitchExpressionTree t, Void p) { supported = false; return null; }
        }

        int sequence(List<? extends StatementTree> stmts, int next, int parent,
                     boolean removable, int brk, int cont) {
            int previous = -1;
            for (int i = stmts.size() - 1; i >= 0; --i) {
                StatementTree stmt = stmts.get(i);
                // javac gives declarators in "int a, b;" overlapping spans.
                if (start(stmt) == previous) supported = false;
                previous = start(stmt);
                next = build(stmt, next, parent, removable, brk, cont);
            }
            return next;
        }

        int build(StatementTree stmt, int next, int parent, boolean removable, int brk, int cont) {
            if (stmt == null) return next;
            if (stmt instanceof BlockTree b)
                return sequence(b.getStatements(), next, parent, true, brk, cont);
            Point n = new Point(stmt, parent, removable, next);
            if (stmt instanceof IfTree test) {
                n.scan(test.getCondition(), null);
                n.successors = new int[] {
                    build(test.getThenStatement(), next, n.id, false, brk, cont),
                    build(test.getElseStatement(), next, n.id, false, brk, cont)
                };
            } else if (stmt instanceof WhileLoopTree loop) {
                n.scan(loop.getCondition(), null);
                int body = build(loop.getStatement(), n.id, n.id, false, next, n.id);
                n.successors = new int[] {body, next};
            } else if (stmt instanceof DoWhileLoopTree loop) {
                n.scan(loop.getCondition(), null);
                int body = build(loop.getStatement(), n.id, n.id, false, next, n.id);
                n.successors = new int[] {body, next};
                return body;
            } else if (stmt instanceof ForLoopTree loop && loop.getCondition() != null) {
                n.scan(loop.getCondition(), null);
                int step = sequence(loop.getUpdate(), n.id, n.id, false, next, n.id);
                int body = build(loop.getStatement(), step, n.id, false, next, step);
                n.successors = new int[] {body, next};
                return sequence(loop.getInitializer(), n.id, n.id, false, next, step);
            } else if (stmt instanceof BreakTree b && b.getLabel() == null && brk >= 0) {
                n.tags.add("jump");
                n.successors[0] = brk;
            } else if (stmt instanceof ContinueTree c && c.getLabel() == null && cont >= 0) {
                n.tags.add("jump");
                n.successors[0] = cont;
            } else if (stmt instanceof ReturnTree || stmt instanceof ThrowTree) {
                n.tags.add("root");
                n.successors[0] = 0;
                n.describe(stmt);
            } else if (stmt instanceof AssertTree || stmt instanceof ExpressionStatementTree ||
                       stmt instanceof VariableTree || stmt instanceof EmptyStatementTree) {
                if (stmt instanceof AssertTree) n.tags.add("root");
                n.describe(stmt);
            } else {
                supported = false;
            }
            return n.id;
        }

        void write(MethodTree method) {
            points.add(null);
            int entry = build(method.getBody(), 0, -1, false, -1, -1);
            if (!supported || entry == 0) return;
            lines.append("cfg\t").append(method.getName()).append('\t').append(entry).append('\n');
            for (int i = 1; i < points.size(); i++) {
                Point n = points.get(i);
                if (n.removable) n.tags.add("cut");
                lines.append("point\t").append(start(n.span)).append('\t').append(end(n.span))
                     .append('\t').append(n.parent).append('\t').append(n.successors[0]);
                if (n.successors.length == 2) lines.append(',').append(n.successors[1]);
                lines.append('\t').append(n.def).append('\t').append(n.copy)
                     .append('\t').append(String.join(",", n.reads))
                     .append('\t').append(String.join(",", n.tags)).append('\n');
            }
        }
    }

    private static String parse(JavaCompiler compiler, StandardJavaFileManager fm, String src)
            throws IOException {
        var input = new SimpleJavaFileObject(URI.create("string:///Input.java"), JavaFileObject.Kind.SOURCE) {
            @Override public CharSequence getCharContent(boolean ignore) { return src; }
        };
        var errors = new DiagnosticCollector<JavaFileObject>();
        var task = (JavacTask) compiler.getTask(null, fm, errors, List.of("-proc:none"), null, List.of(input));
        CompilationUnitTree unit = task.parse().iterator().next();
        if (errors.getDiagnostics().stream().anyMatch(d -> d.getKind() == Diagnostic.Kind.ERROR))
            return "ERROR\n";
        var scanner = new Ast(unit, Trees.instance(task).getSourcePositions());
        scanner.scan(unit, null);
        scanner.new Helpers().write();
        return scanner.lines.toString();
    }

    public static void main(String[] args) throws IOException {
        var compiler = ToolProvider.getSystemJavaCompiler();
        var in = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        var out = new PrintWriter(new OutputStreamWriter(System.out, StandardCharsets.UTF_8), true);
        try (var fm = compiler.getStandardFileManager(null, null, StandardCharsets.UTF_8)) {
            for (String line; (line = in.readLine()) != null;) {
                String src = new String(Base64.getDecoder().decode(line), StandardCharsets.UTF_8);
                out.print(parse(compiler, fm, src));
                out.println(".");
            }
        }
    }
}
