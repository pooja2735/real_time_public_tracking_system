from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('tracker', '0001_initial'),
    ]

    operations = [
        migrations.CreateModel(
            name='BusPosition',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('lat', models.FloatField()),
                ('lon', models.FloatField()),
                ('ts', models.DateTimeField(auto_now_add=True)),
                ('bus', models.ForeignKey(on_delete=models.deletion.CASCADE, related_name='positions', to='tracker.bus')),
            ],
            options={
                'ordering': ['-ts'],
            },
        ),
    ]
