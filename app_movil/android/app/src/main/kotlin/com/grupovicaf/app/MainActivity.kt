package com.grupovicaf.app

import android.app.NotificationChannel
import android.app.NotificationManager
import android.os.Build
import android.os.Bundle
import io.flutter.embedding.android.FlutterActivity

class MainActivity : FlutterActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // Canal «correo» (el que usa api/push.py). Importancia alta: el aviso baja
        // desde la parte superior con sonido y queda en la barra de estado.
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val canal = NotificationChannel("correo", "Correo nuevo", NotificationManager.IMPORTANCE_HIGH)
            canal.description = "Avisos de correos que llegan a tus cuentas"
            canal.setShowBadge(true)
            getSystemService(NotificationManager::class.java).createNotificationChannel(canal)
        }
    }
}
