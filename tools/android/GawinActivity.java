// The Java entry of every Gawin APK (gawinc builds it in; see build_dex.sh).
// The Gawin program itself is a normal Linux executable, packed into the APK as lib/<abi>/libgawinmain.so, so that Android
// unpacks it into the app's folder for native code, the one place an app may start programs from. This activity starts it,
// and shows what it writes (println) while it runs.
//
// When the program opens a window (std's `window` and `gui`), it connects to a local socket of this activity, and gets a surface that
// fills the screen instead of the text. The pixels go through a file that both have in memory, everything else through the socket:
//   program -> activity:  int command, a, b, c, n; n bytes of UTF-8            (see command())
//   activity -> program:  int kind, key, flags, button; float x, y, wheel; int n; n bytes of UTF-8      (kinds as in std/window/Window.gw)
// The other half is std/window/linux/AndroidWindow.gw.
package dev.gawin;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.DialogInterface;
import android.content.Intent;
import android.content.res.Configuration;
import android.database.Cursor;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Typeface;
import android.net.ConnectivityManager;
import android.net.LinkProperties;
import android.net.LocalServerSocket;
import android.net.LocalSocket;
import android.net.Network;
import android.net.Uri;
import android.os.Bundle;
import android.os.FileObserver;
import android.os.Process;
import android.provider.OpenableColumns;
import android.text.InputType;
import android.view.InputDevice;
import android.view.KeyCharacterMap;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.SurfaceHolder;
import android.view.SurfaceView;
import android.view.View;
import android.view.WindowManager;
import android.view.inputmethod.BaseInputConnection;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputConnection;
import android.view.inputmethod.InputMethodManager;
import android.widget.ScrollView;
import android.widget.TextView;
import java.io.DataInputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.io.RandomAccessFile;
import java.io.Reader;
import java.net.InetAddress;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.MappedByteBuffer;
import java.nio.channels.FileChannel;
import java.util.concurrent.LinkedBlockingQueue;

public class GawinActivity extends Activity {
    private TextView out;
    private ScrollView scroll;
    private final StringBuilder text = new StringBuilder();
    private java.lang.Process program;

    // the kinds of events, as in std/window/Window.gw
    static final int KEY_DOWN = 0, KEY_UP = 1, TEXT = 2, MOVE = 3, DOWN = 4, UP = 5, LEAVE = 6, WHEEL = 7, RESIZED = 8, FOCUS = 9, BLUR = 10, CLOSE = 11, TOUCH = 100, SHOWN = 200, REPLY = 201;

    private Window window;                                      // null: the program has none
    private LocalServerSocket door;
    private File pixels;
    private FileObserver watcher;
    private Uri saveTo;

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
            final String name = "gawin-" + getPackageName() + "-" + Process.myPid() + "-" + System.nanoTime();
            pixels = new File(getCacheDir(), "window-" + Process.myPid() + ".pixels");
            door = new LocalServerSocket(name);
            pb.environment().put("GAWIN_WINDOW", name);
            pb.environment().put("GAWIN_WINDOW_PIXELS", pixels.getPath());
            pb.environment().put("GAWIN_DARK", isDark() ? "1" : "0");
            pb.environment().put("GAWIN_DNS", nameServers());
            new Thread(new Runnable() { public void run() { openDoor(); } }).start();
            program = pb.start();
            program.getOutputStream().close();                  // no input
            Reader in = new InputStreamReader(program.getInputStream(), "UTF-8");
            char[] buf = new char[4096];
            int n;
            while ((n = in.read(buf)) > 0) show(new String(buf, 0, n));
            final int code = program.waitFor();
            door.close();
            if (code != 0) show("\n[the program ended with exit code " + code + "]\n");
            runOnUiThread(new Runnable() {
                public void run() {
                    if (window == null) return;
                    window = null;
                    if (code == 0) finish(); else setContentView(scroll);              // an error can be read
                }
            });
        } catch (Exception e) {
            show("[could not start the program: " + e + "]\n");
        }
    }

    private boolean isDark() { return (getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK) == Configuration.UI_MODE_NIGHT_YES; }

    // Android tells its name servers only to Java
    private String nameServers() {
        StringBuilder s = new StringBuilder();
        try {
            ConnectivityManager m = (ConnectivityManager) getSystemService(Context.CONNECTIVITY_SERVICE);
            Network n = m.getActiveNetwork();
            LinkProperties p = n == null ? null : m.getLinkProperties(n);
            if (p != null) for (InetAddress a : p.getDnsServers()) if (a.getAddress().length == 4) s.append(s.length() > 0 ? "," : "").append(a.getHostAddress());
        } catch (Exception e) { }
        return s.toString();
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

    // ---------------------------------------------------------------- the window
    private void openDoor() {
        try {
            while (true) {
                LocalSocket s = door.accept();
                if (s.getPeerCredentials().getUid() != Process.myUid()) { s.close(); continue; }          // only our own program
                final Window w = new Window(s);
                runOnUiThread(new Runnable() { public void run() { w.start(); } });
                w.listen();
            }
        } catch (IOException e) { }                             // the program has ended
    }

    class Window implements SurfaceHolder.Callback {
        final LocalSocket socket;
        final DataInputStream in;
        final OutputStream back;
        final LinkedBlockingQueue<byte[]> answers = new LinkedBlockingQueue<byte[]>();
        Surface view;
        Bitmap picture;
        MappedByteBuffer map;
        int width, height;
        volatile boolean ready;

        Window(LocalSocket s) throws IOException { socket = s; in = new DataInputStream(s.getInputStream()); back = s.getOutputStream(); }

        void start() {                                          // on the thread of the activity
            window = this;
            if (getActionBar() != null) getActionBar().hide();
            getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
            view = new Surface(GawinActivity.this, this);
            view.getHolder().addCallback(this);
            setContentView(view);
            view.requestFocus();
            new Thread(new Runnable() { public void run() { writeAnswers(); } }).start();
        }

        // events are written by a thread of their own: the activity never waits for the program
        void send(int kind, int key, int flags, int button, float x, float y, float wheel, String s) {
            byte[] t;
            try { t = s == null ? new byte[0] : s.getBytes("UTF-8"); } catch (IOException e) { return; }
            ByteBuffer b = ByteBuffer.allocate(32 + t.length).order(ByteOrder.LITTLE_ENDIAN);
            b.putInt(kind).putInt(key).putInt(flags).putInt(button).putFloat(x).putFloat(y).putFloat(wheel).putInt(t.length).put(t);
            answers.add(b.array());
        }
        void writeAnswers() {
            try { while (true) back.write(answers.take()); } catch (IOException e) { } catch (InterruptedException e) { }
        }

        int number() throws IOException { return Integer.reverseBytes(in.readInt()); }
        void listen() {
            try {
                while (true) {
                    final int what = number(), a = number(), b = number(), c = number(), n = number();
                    byte[] t = new byte[Math.max(0, Math.min(n, 64 << 20))];
                    in.readFully(t);
                    final String s = new String(t, "UTF-8");
                    if (what == 2) { draw(a, b); send(SHOWN, 0, 0, 0, 0, 0, 0, null); continue; }
                    runOnUiThread(new Runnable() { public void run() { command(what, a, b, c, s); } });
                }
            } catch (IOException e) { }
        }

        void draw(int w, int h) {
            synchronized (this) {
                if (!ready || map == null || w != width || h != height) return;
                if (picture == null || picture.getWidth() != w || picture.getHeight() != h) picture = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888);
                map.rewind();
                picture.copyPixelsFromBuffer(map);
                Canvas c = view.getHolder().lockCanvas();
                if (c == null) return;
                c.drawBitmap(picture, 0, 0, null);
                view.getHolder().unlockCanvasAndPost(c);
            }
        }

        public void surfaceCreated(SurfaceHolder h) { }
        public void surfaceChanged(SurfaceHolder holder, int format, int w, int h) {
            synchronized (this) {
                try {
                    RandomAccessFile f = new RandomAccessFile(pixels, "rw");
                    if (f.length() < 4L * w * h) f.setLength(4L * w * h);          // (never smaller: the program may still have the old size in memory)
                    map = f.getChannel().map(FileChannel.MapMode.READ_WRITE, 0, 4L * w * h);
                    f.close();
                } catch (IOException e) { show("[no memory for the window: " + e + "]\n"); return; }
                width = w; height = h; ready = true;
            }
            send(RESIZED, w, h, 0, 0, 0, getResources().getDisplayMetrics().density, null);
        }
        public void surfaceDestroyed(SurfaceHolder h) { synchronized (this) { ready = false; } }

        void command(int what, int a, int b, int c, String s) {
            InputMethodManager keyboard = (InputMethodManager) getSystemService(Context.INPUT_METHOD_SERVICE);
            ClipboardManager clip = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
            int cut = s.indexOf('\0');
            String title = cut < 0 ? "" : s.substring(0, cut), rest = cut < 0 ? s : s.substring(cut + 1);
            switch (what) {
                case 1: case 3: setTitle(s); break;
                case 4:                                          // something is typed: the keyboard
                    if (a != 0) { view.typing = true; view.requestFocus(); keyboard.showSoftInput(view, 0); }
                    else { view.typing = false; keyboard.hideSoftInputFromWindow(view.getWindowToken(), 0); }
                    break;
                case 5: clip.setPrimaryClip(ClipData.newPlainText("text", s)); break;
                case 6: {
                    ClipData d = clip.getPrimaryClip();
                    send(REPLY, 0, 0, 0, 0, 0, 0, d == null || d.getItemCount() == 0 ? "" : d.getItemAt(0).coerceToText(GawinActivity.this).toString());
                    break;
                }
                case 7: ask(title, rest, a != 0); break;
                case 8: case 9: {
                    Intent i = new Intent(what == 8 ? Intent.ACTION_OPEN_DOCUMENT : Intent.ACTION_CREATE_DOCUMENT);
                    i.addCategory(Intent.CATEGORY_OPENABLE);
                    i.setType("*/*");
                    if (what == 9) i.putExtra(Intent.EXTRA_TITLE, rest.length() > 0 ? rest : "file.txt");
                    try { startActivityForResult(i, what); } catch (Exception e) { send(REPLY, 0, 0, 0, 0, 0, 0, ""); }
                    break;
                }
                case 10: finish(); break;
            }
        }
        void ask(String title, String s, boolean question) {
            DialogInterface.OnClickListener l = new DialogInterface.OnClickListener() {
                public void onClick(DialogInterface d, int which) { send(REPLY, 0, 0, which == DialogInterface.BUTTON_POSITIVE ? 0 : which == DialogInterface.BUTTON_NEGATIVE ? 1 : 2, 0, 0, 0, null); }
            };
            AlertDialog.Builder b = new AlertDialog.Builder(GawinActivity.this).setTitle(title).setMessage(s);
            if (question) b.setPositiveButton(android.R.string.yes, l).setNegativeButton(android.R.string.no, l).setNeutralButton(android.R.string.cancel, l);
            else b.setPositiveButton(android.R.string.ok, l);
            b.setOnCancelListener(new DialogInterface.OnCancelListener() { public void onCancel(DialogInterface d) { send(REPLY, 0, 0, 2, 0, 0, 0, null); } });
            b.show();
        }
    }

    // a file that the user has picked is copied into the app's folder, where the program can read it; one to save is copied back when
    // the program has written it
    @Override
    protected void onActivityResult(final int request, int result, Intent data) {
        final Window w = window;
        if (w == null || (request != 8 && request != 9)) return;
        final Uri uri = result == RESULT_OK && data != null ? data.getData() : null;
        if (uri == null) { w.send(REPLY, 0, 0, 0, 0, 0, 0, ""); return; }
        new Thread(new Runnable() {
            public void run() {
                String path = "";
                try {
                    File dir = new File(getCacheDir(), request == 8 ? "picked" : "saved");
                    dir.mkdirs();
                    final File f = new File(dir, nameOf(uri));
                    if (request == 8) copy(getContentResolver().openInputStream(uri), new FileOutputStream(f));
                    else {
                        f.delete();
                        saveTo = uri;
                        final String name = f.getName();
                        watcher = new FileObserver(dir.getPath(), FileObserver.CLOSE_WRITE) {
                            @Override
                            public void onEvent(int what, String p) {
                                if (!name.equals(p)) return;
                                try { copy(new FileInputStream(f), getContentResolver().openOutputStream(saveTo, "wt")); }
                                catch (Exception e) { show("[could not save " + name + ": " + e + "]\n"); }
                            }
                        };
                        watcher.startWatching();
                    }
                    path = f.getPath();
                } catch (Exception e) { show("[could not open the file: " + e + "]\n"); }
                w.send(REPLY, 0, 0, 0, 0, 0, 0, path);
            }
        }).start();
    }
    private String nameOf(Uri uri) {
        String name = null;
        Cursor c = getContentResolver().query(uri, null, null, null, null);
        if (c != null) {
            int i = c.getColumnIndex(OpenableColumns.DISPLAY_NAME);
            if (i >= 0 && c.moveToFirst()) name = c.getString(i);
            c.close();
        }
        name = name == null ? "file" : name.replace('/', '_');
        return name.length() == 0 || name.startsWith(".") ? "file" + name : name;
    }
    private static void copy(InputStream from, OutputStream to) throws IOException {
        try {
            byte[] b = new byte[65536];
            int n;
            while ((n = from.read(b)) > 0) to.write(b, 0, n);
        } finally { from.close(); to.close(); }
    }

    @Override
    public void onBackPressed() { if (window != null) window.send(CLOSE, 0, 0, 0, 0, 0, 0, null); else super.onBackPressed(); }
    @Override
    protected void onPause() { super.onPause(); if (window != null) window.send(BLUR, 0, 0, 0, 0, 0, 0, null); }
    @Override
    protected void onResume() { super.onResume(); if (window != null) window.send(FOCUS, 0, 0, 0, 0, 0, 0, null); }
    @Override
    protected void onDestroy() {
        if (program != null) program.destroy();
        if (pixels != null) pixels.delete();
        super.onDestroy();
    }

    // ---------------------------------------------------------------- fingers, mouse, keyboard
    static class Surface extends SurfaceView {
        final Window w;
        boolean typing;
        Surface(Context c, Window w) { super(c); this.w = w; setFocusable(true); setFocusableInTouchMode(true); }

        @Override
        public boolean onTouchEvent(MotionEvent e) {
            int a = e.getActionMasked();
            float x = e.getX(), y = e.getY();
            if (e.getToolType(0) == MotionEvent.TOOL_TYPE_MOUSE) {
                if (a == MotionEvent.ACTION_DOWN) { mouse = e.getButtonState(); w.send(DOWN, 0, flags(e.getMetaState()), button(mouse), x, y, 0, null); }
                else if (a == MotionEvent.ACTION_UP) w.send(UP, 0, flags(e.getMetaState()), button(mouse), x, y, 0, null);
                else if (a == MotionEvent.ACTION_MOVE) w.send(MOVE, 0, flags(e.getMetaState()), 0, x, y, 0, null);
                return true;
            }
            if (a == MotionEvent.ACTION_DOWN) w.send(TOUCH, 0, 0, 0, x, y, 0, null);
            else if (a == MotionEvent.ACTION_MOVE) w.send(TOUCH + 1, 0, 0, 0, x, y, 0, null);
            else if (a == MotionEvent.ACTION_UP) w.send(TOUCH + 2, 0, 0, 0, x, y, 0, null);
            else if (a == MotionEvent.ACTION_CANCEL || a == MotionEvent.ACTION_POINTER_DOWN) w.send(TOUCH + 3, 0, 0, 0, x, y, 0, null);
            return true;
        }
        int mouse;
        static int button(int state) { return (state & MotionEvent.BUTTON_SECONDARY) != 0 ? 1 : (state & MotionEvent.BUTTON_TERTIARY) != 0 ? 2 : 0; }
        @Override
        public boolean onHoverEvent(MotionEvent e) {
            w.send(e.getActionMasked() == MotionEvent.ACTION_HOVER_EXIT ? LEAVE : MOVE, 0, flags(e.getMetaState()), 0, e.getX(), e.getY(), 0, null);
            return true;
        }
        @Override
        public boolean onGenericMotionEvent(MotionEvent e) {
            if ((e.getSource() & InputDevice.SOURCE_CLASS_POINTER) == 0 || e.getActionMasked() != MotionEvent.ACTION_SCROLL) return super.onGenericMotionEvent(e);
            w.send(WHEEL, 0, flags(e.getMetaState()), 0, e.getX(), e.getY(), e.getAxisValue(MotionEvent.AXIS_VSCROLL), null);
            return true;
        }

        static int flags(int meta) {
            boolean altGr = (meta & KeyEvent.META_ALT_RIGHT_ON) != 0;
            return ((meta & KeyEvent.META_SHIFT_ON) != 0 ? 1 : 0) | ((meta & KeyEvent.META_CTRL_ON) != 0 ? 2 : 0) | ((meta & KeyEvent.META_ALT_ON) != 0 && !altGr ? 4 : 0);
        }
        // the numbers of `window::Key`
        static int key(int k) {
            if (k >= KeyEvent.KEYCODE_A && k <= KeyEvent.KEYCODE_Z) return 1 + k - KeyEvent.KEYCODE_A;
            if (k >= KeyEvent.KEYCODE_0 && k <= KeyEvent.KEYCODE_9) return 27 + k - KeyEvent.KEYCODE_0;
            if (k >= KeyEvent.KEYCODE_F1 && k <= KeyEvent.KEYCODE_F12) return 37 + k - KeyEvent.KEYCODE_F1;
            switch (k) {
                case KeyEvent.KEYCODE_ENTER: case KeyEvent.KEYCODE_NUMPAD_ENTER: return 49;
                case KeyEvent.KEYCODE_ESCAPE: return 50;
                case KeyEvent.KEYCODE_DEL: return 51;
                case KeyEvent.KEYCODE_TAB: return 52;
                case KeyEvent.KEYCODE_SPACE: return 53;
                case KeyEvent.KEYCODE_DPAD_LEFT: return 54;
                case KeyEvent.KEYCODE_DPAD_RIGHT: return 55;
                case KeyEvent.KEYCODE_DPAD_UP: return 56;
                case KeyEvent.KEYCODE_DPAD_DOWN: return 57;
                case KeyEvent.KEYCODE_MOVE_HOME: return 58;
                case KeyEvent.KEYCODE_MOVE_END: return 59;
                case KeyEvent.KEYCODE_PAGE_UP: return 60;
                case KeyEvent.KEYCODE_PAGE_DOWN: return 61;
                case KeyEvent.KEYCODE_INSERT: return 62;
                case KeyEvent.KEYCODE_FORWARD_DEL: return 63;
                case KeyEvent.KEYCODE_SHIFT_LEFT: case KeyEvent.KEYCODE_SHIFT_RIGHT: return 64;
                case KeyEvent.KEYCODE_CTRL_LEFT: case KeyEvent.KEYCODE_CTRL_RIGHT: return 65;
                case KeyEvent.KEYCODE_ALT_LEFT: return 66;
                case KeyEvent.KEYCODE_META_LEFT: case KeyEvent.KEYCODE_META_RIGHT: return 67;
                case KeyEvent.KEYCODE_PLUS: case KeyEvent.KEYCODE_NUMPAD_ADD: return 68;
                case KeyEvent.KEYCODE_MINUS: case KeyEvent.KEYCODE_NUMPAD_SUBTRACT: return 69;
                case KeyEvent.KEYCODE_COMMA: return 70;
                case KeyEvent.KEYCODE_PERIOD: return 71;
            }
            return 0;
        }
        int accent;
        @Override
        public boolean onKeyDown(int k, KeyEvent e) {
            if (e.isSystem() || k == KeyEvent.KEYCODE_BACK) return super.onKeyDown(k, e);
            int f = flags(e.getMetaState());
            w.send(KEY_DOWN, key(k), f | (e.getRepeatCount() > 0 ? 8 : 0), 0, 0, 0, 0, null);
            int c = e.getUnicodeChar();
            if ((c & KeyCharacterMap.COMBINING_ACCENT) != 0) { accent = c & KeyCharacterMap.COMBINING_ACCENT_MASK; return true; }
            if (c >= 32 && c != 127 && (f & 6) == 0) {
                if (accent != 0) { int both = KeyEvent.getDeadChar(accent, c); accent = 0; if (both != 0) c = both; }
                w.send(TEXT, 0, 0, 0, 0, 0, 0, new String(Character.toChars(c)));
            }
            return true;
        }
        @Override
        public boolean onKeyUp(int k, KeyEvent e) {
            if (e.isSystem() || k == KeyEvent.KEYCODE_BACK) return super.onKeyUp(k, e);
            w.send(KEY_UP, key(k), flags(e.getMetaState()), 0, 0, 0, 0, null);
            return true;
        }

        @Override
        public boolean onCheckIsTextEditor() { return typing; }
        @Override
        public InputConnection onCreateInputConnection(EditorInfo info) {
            info.inputType = InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS | InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD;
            info.imeOptions = EditorInfo.IME_FLAG_NO_EXTRACT_UI | EditorInfo.IME_FLAG_NO_FULLSCREEN | EditorInfo.IME_ACTION_NONE;
            return new BaseInputConnection(this, false) {
                @Override
                public boolean commitText(CharSequence s, int at) {
                    String t = s.toString();
                    super.commitText("", at);                    // what was being composed is over
                    for (int i = 0; i < t.length(); ) {
                        int c = t.codePointAt(i);
                        i += Character.charCount(c);
                        if (c == '\n') { w.send(KEY_DOWN, 49, 0, 0, 0, 0, 0, null); w.send(KEY_UP, 49, 0, 0, 0, 0, 0, null); }
                        else if (c >= 32) w.send(TEXT, 0, 0, 0, 0, 0, 0, new String(Character.toChars(c)));
                    }
                    return true;
                }
                @Override
                public boolean finishComposingText() {           // a word that was never committed
                    android.text.Editable e = getEditable();
                    int a = getComposingSpanStart(e), b = getComposingSpanEnd(e);
                    String t = a >= 0 && b > a ? e.subSequence(a, b).toString() : "";
                    super.finishComposingText();
                    e.clear();
                    if (t.length() > 0) commitText(t, 1);
                    return true;
                }
                @Override
                public boolean deleteSurroundingText(int before, int after) {
                    for (int i = 0; i < before; i++) { w.send(KEY_DOWN, 51, 0, 0, 0, 0, 0, null); w.send(KEY_UP, 51, 0, 0, 0, 0, 0, null); }
                    for (int i = 0; i < after; i++) { w.send(KEY_DOWN, 63, 0, 0, 0, 0, 0, null); w.send(KEY_UP, 63, 0, 0, 0, 0, 0, null); }
                    return true;
                }
                @Override
                public boolean performEditorAction(int what) { w.send(KEY_DOWN, 49, 0, 0, 0, 0, 0, null); w.send(KEY_UP, 49, 0, 0, 0, 0, 0, null); return true; }
            };
        }
    }
}
