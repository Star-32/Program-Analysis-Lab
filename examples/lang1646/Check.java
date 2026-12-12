import java.math.BigDecimal;
import java.nio.file.Path;
import java.util.Arrays;
import org.apache.commons.lang3.math.NumberUtils;
import org.junit.platform.engine.discovery.DiscoverySelectors;
import org.junit.platform.launcher.core.LauncherDiscoveryRequestBuilder;
import org.junit.platform.launcher.core.LauncherFactory;
import org.junit.platform.launcher.listeners.SummaryGeneratingListener;
import org.opentest4j.AssertionFailedError;

/** Run one real Jupiter test. Both class paths must load the chosen source build. */
public class Check {
    static final String TEST = "org.apache.commons.lang3.math.NumberUtilsTest";

    static boolean target(Throwable cause) {
        if (!(cause instanceof AssertionFailedError error)) return false;
        return error.getMessage().startsWith("Input: 0.e-2345 ==> ")
            && Float.valueOf(0).equals(error.getExpected().getValue())
            && new BigDecimal("0E-2345").equals(error.getActual().getValue())
            && Arrays.stream(error.getStackTrace()).anyMatch(frame ->
                TEST.equals(frame.getClassName()) && "assertCreateNumberZero".equals(frame.getMethodName()));
    }

    public static void main(String[] args) throws Exception {
        var origin = NumberUtils.class.getProtectionDomain().getCodeSource().getLocation();
        if (!Path.of(origin.toURI()).toRealPath().equals(Path.of(args[0]).toRealPath()))
            throw new AssertionError("Unexpected NumberUtils class path: " + origin);
        var request = LauncherDiscoveryRequestBuilder.request()
            .selectors(DiscoverySelectors.selectMethod(TEST, "testCreateNumberZero")).build();
        var listener = new SummaryGeneratingListener();
        LauncherFactory.create().execute(request, listener);
        var report = listener.getSummary();
        if (report.getTestsFoundCount() != 1 || report.getTestsStartedCount() != 1 ||
                report.getContainersFailedCount() != 0) throw new AssertionError("Expected one running test");
        if (args[1].equals("before")) {
            if (report.getTestsFailedCount() != 1 || report.getFailures().size() != 1 ||
                    !target(report.getFailures().get(0).getException()))
                throw new AssertionError("Missing the original LANG-1646 failure");
            System.out.println("before  0.e-2345  expected Float(0.0), got BigDecimal(0E-2345)");
        } else {
            if (report.getTestsSucceededCount() != 1 || report.getTotalFailureCount() != 0)
                throw new AssertionError("The fixed revision must pass");
            System.out.println("after   testCreateNumberZero passed");
        }
    }
}
