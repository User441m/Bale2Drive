package ir.bale2drive;

import android.app.Activity;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.text.InputType;
import android.webkit.*;
import android.widget.*;
import com.chaquo.python.*;
import com.chaquo.python.android.AndroidPlatform;

public class MainActivity extends Activity {
    private ValueCallback<Uri[]> picker;

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        if (!Python.isStarted()) Python.start(new AndroidPlatform(this));
        PyObject py = Python.getInstance().getModule("mobile");
        java.util.List<PyObject> saved = py.callAttr("saved").asList();

        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(40, 80, 40, 40);
        EditText token = field(box, "Bot token", saved.get(0).toString());
        EditText chat = field(box, "Channel ID", saved.get(1).toString());
        EditText pass = field(box, "Encryption password", "");
        pass.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        Button go = new Button(this);
        go.setText("Open");
        box.addView(go);
        setContentView(box);

        go.setOnClickListener(v -> {
            if (token.length() == 0 || pass.length() == 0) return;
            go.setEnabled(false);
            String t = token.getText().toString().trim(), c = chat.getText().toString().trim(),
                   p = pass.getText().toString();
            new Thread(() -> {
                try {
                    String url = py.callAttr("start", t, c, p).toString();
                    runOnUiThread(() -> show(url));
                } catch (Exception e) {
                    runOnUiThread(() -> {
                        go.setEnabled(true);
                        Toast.makeText(this, e.getMessage(), Toast.LENGTH_LONG).show();
                    });
                }
            }).start();
        });
    }

    private EditText field(LinearLayout box, String hint, String value) {
        EditText e = new EditText(this);
        e.setHint(hint);
        e.setSingleLine();
        e.setText(value);
        box.addView(e);
        return e;
    }

    private void show(String url) {
        WebView web = new WebView(this);
        web.getSettings().setJavaScriptEnabled(true);
        web.setWebViewClient(new WebViewClient());
        web.setWebChromeClient(new WebChromeClient() {
            @Override public boolean onShowFileChooser(WebView w, ValueCallback<Uri[]> cb, FileChooserParams params) {
                picker = cb;
                Intent i = params.createIntent();
                i.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
                startActivityForResult(i, 1);
                return true;
            }
        });
        // downloads are handed to the phone's browser
        web.setDownloadListener((link, ua, cd, mime, len) ->
                startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(link))));
        setContentView(web);
        web.loadUrl(url);
    }

    @Override protected void onActivityResult(int request, int result, Intent data) {
        if (request != 1 || picker == null) return;
        Uri[] uris = null;
        if (result == RESULT_OK && data != null) {
            if (data.getClipData() != null) {
                uris = new Uri[data.getClipData().getItemCount()];
                for (int i = 0; i < uris.length; i++) uris[i] = data.getClipData().getItemAt(i).getUri();
            } else if (data.getData() != null) uris = new Uri[]{data.getData()};
        }
        picker.onReceiveValue(uris);
        picker = null;
    }
}
