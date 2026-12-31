// The Java entry of every Gawin APK (gawinc builds it in; see build_dex.sh).
// The Gawin program itself is a normal Linux executable, packed into the APK as lib/<abi>/libgawinmain.so, so that Android
// unpacks it into the app's folder for native code, the one place an app may start programs from. This activity starts it,
// and shows what it writes (println) while it runs.
package dev.gawin;

import android.app.Activity;
import android.graphics.Typeface;
import android.os.Bundle;
import android.view.View;
import android.widget.ScrollView;
import android.widget.TextView;
import java.io.InputStreamReader;
import java.io.Reader;

public class GawinActivity extends Activity {
    private TextView out;
    private ScrollView scroll;
    private final StringBuilder text = new StringBuilder();
    private Process program;

    @Override
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        out = new TextView(this);
        out.setTypeface(Typeface.MONOSPACE);
        out.setTextIsSelectable(true);
        int pad = (int) (12 * getResources().getDisplayMetrics().density);
        out.setPadding(pad, pad, pad, pad);
        scroll = new ScrollView(this);
        scroll.addView(out);
        setContentView(scroll);
        new Thread(new Runnable() { public void run() { runProgram(); } }).start();
    }

    private void runProgram() {
        String exe = getApplicationInfo().nativeLibraryDir + "/libgawinmain.so";
        try {
            ProcessBuilder pb = new ProcessBuilder(exe);
            pb.redirectErrorStream(true);                       // println and eprintln, in the order they come
            pb.directory(getFilesDir());                        // the program works in the app's own folder
            pb.environment().put("HOME", getFilesDir().getPath());
            pb.environment().put("TMPDIR", getCacheDir().getPath());
            program = pb.start();
            program.getOutputStream().close();                  // no input (yet)
            Reader in = new InputStreamReader(program.getInputStream(), "UTF-8");
            char[] buf = new char[4096];
            int n;
            while ((n = in.read(buf)) > 0) show(new String(buf, 0, n));
            int code = program.waitFor();
            if (code != 0) show("\n[the program ended with exit code " + code + "]\n");
        } catch (Exception e) {
            show("[could not start the program: " + e + "]\n");
        }
    }

    private void show(final String s) {
        runOnUiThread(new Runnable() {
            public void run() {
                text.append(s);
                out.setText(text);
                scroll.post(new Runnable() { public void run() { scroll.fullScroll(View.FOCUS_DOWN); } });
            }
        });
    }

    @Override
    protected void onDestroy() {
        if (program != null) program.destroy();
        super.onDestroy();
    }
}
