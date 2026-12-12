import com.sun.source.tree.*;
import com.sun.source.util.*;
import java.io.*;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.util.*;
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

    private void emit(String kind, int group, Tree t, String def, Collection<String> uses) {
        if (start(t) < 0 || end(t) <= start(t)) return;
        lines.append(kind).append('\t').append(group).append('\t')
             .append(start(t)).append('\t').append(end(t)).append('\t')
             .append(def).append('\t').append(String.join(",", uses)).append('\n');
    }

    private void group(String kind, List<? extends Tree> nodes) {
        int id = nextGroup++;
        for (Tree node : nodes) emit(kind, id, node, "", List.of());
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
        int id = nextGroup++;
        for (StatementTree stmt : tree.getStatements()) {
            String def = "";
            Tree rhs = stmt;
            if (stmt instanceof VariableTree var) {
                def = var.getName().toString();
                rhs = var.getInitializer();
            } else if (stmt instanceof ExpressionStatementTree es &&
                       es.getExpression() instanceof AssignmentTree a &&
                       a.getVariable() instanceof IdentifierTree name) {
                def = name.getName().toString();
                rhs = a.getExpression();
            }
            Set<String> uses = new TreeSet<>();
            new TreeScanner<Void, Void>() {
                @Override public Void visitIdentifier(IdentifierTree t, Void unused) {
                    uses.add(t.getName().toString());
                    return null;
                }
            }.scan(rhs, null);
            emit("stmt", id, stmt, def, uses);
        }
        return super.visitBlock(tree, p);
    }

    @Override public Void visitNewArray(NewArrayTree tree, Void p) {
        if (tree.getInitializers() != null) group("array", tree.getInitializers());
        return super.visitNewArray(tree, p);
    }

    @Override public Void visitIf(IfTree tree, Void p) {
        int id = nextGroup++;
        emit("if", id, tree, "", List.of());
        emit("branch", id, tree.getThenStatement(), "", List.of());
        if (tree.getElseStatement() != null)
            emit("branch", id, tree.getElseStatement(), "", List.of());
        return super.visitIf(tree, p);
    }

    @Override public Void visitBinary(BinaryTree tree, Void p) {
        emit("expr", -1, tree, "", List.of());
        return super.visitBinary(tree, p);
    }

    @Override public Void visitLiteral(LiteralTree tree, Void p) {
        if (tree.getKind() == Tree.Kind.INT_LITERAL) emit("int", -1, tree, "", List.of());
        return super.visitLiteral(tree, p);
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
