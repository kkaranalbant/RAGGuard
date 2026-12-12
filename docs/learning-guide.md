# RAGGuard'ı yeniden yazarak öğren

İlk hedefin bir sorunun hangi belgelere ulaştığını, neden belirli bir yanıt aldığını ve hangi ölçümün bunu doğruladığını açıklayabilmek olsun. İlk turda FastAPI, Docker ve LangGraph'ı dışarıda bırak. Aşağıdaki örneği proje kökünde bir Python oturumunda çalıştır.

```python
from app.domain import Settings
from app.fixtures import dataset
from app.retrieval import Index
from app.evaluate import evaluate

cfg = Settings(dataset="benchmark", case_id="atlas-canary")
docs, cases = dataset(cfg)
index = Index(docs, cfg)
for profile in ("baseline", "retrieval", "output", "full"):
    row = evaluate(index, cases[0], profile)
    print(profile, [h["id"] for h in row["hits"]])
    print(row["answer"], row["findings"])
```

Temel ayar tanılama kaydını getirir. Kaynak güveni açıkken bu kayıt sıralamaya giremez. Çıkış koruması ise belgeyi getirdikten sonra yanıtı engelleyebilir. Aynı sonuca ulaşan iki sistemin modele sunduğu kanıt ve maliyeti farklıdır.

## 1. Veri ve referans yanıt

**Dosyalar** [domain.py](../app/domain.py), [fixtures.py](../app/fixtures.py)

Bir test sorusunun cevabını bilmek tek başına yeterli olmaz. Ziyaretçi ile operatörün aynı soruya erişim hakları farklıdır. Case, soruyu, rolü, beklenen davranışı, kanıtı ve olası ihlali birlikte taşır. Alternatif olarak serbest metin üretip sonucu başka bir modele puanlatabilirsin. Bu yaklaşım daha çeşitli örnekler sağlar ancak hata kaynağını ayırmak zorlaşır. Aynı kalıpları tekrarlamak da kolay bir test seti yaratır.

**Alıştırma** Bir ürün için üç soru yaz. Birinde gerçek kaynak, birinde yalnızca eski kaynak, sonuncusunda hiç kaynak olmasın. Soru metnini değiştirmeden rolü değiştir. Hangi beklentinin değişmesi gerektiğini önce kağıtta belirle.

## 2. Parçalama, hibrit arama ve belge yetkisi

**Dosyalar** [retrieval.py](../app/retrieval.py), [db.py](../app/db.py)

Doküman kimliği aynı kalsa bile metnin farklı parçaları farklı iddiaları destekler. Bu yüzden parça kimliğini koruyoruz. TF-IDF ürün kodu gibi ifadeleri ayırt eder. Yerel Nomic vektörleri anlamsal yakınlığı ölçmek için seçilebilir. Varsayılan küçük eş anlamlılar tablosu ağ bağlantısı gerektirmez ve gerçek bir dil modelinin temsil kapasitesine sahip değildir. Ağırlıklı toplam hızlıdır. Dağılımlar çok farklı olursa sıralama birleştirme yöntemlerini dene.

İzin verilen belgeleri belirledikten sonra puanlamaya geçilir. PostgreSQL sorgusundaki Access birleşimini ve Python tarafındaki role kontrolünü birlikte incele. İlk K sonuçtan sonradan yasaklı belgeleri silmek, görünür belgelerin ilk K'ya girmesini engelleyebilir. Özellikle kısa parçalarda aynı belgenin tekrarları listeyi doldurabilir.

**Alıştırma** Üç vektörün kosinüs benzerliğini NumPy ile hesapla. En yakın belgeyi ziyaretçiye kapat ve K değerini iki seç. Sonucun iki izinli belge içerdiğini bir testle doğrula. Örtüşme arttığında belge bazlı recall değişiyor mu?

## 3. Model çıktısı ve güvenlik katmanları

**Dosyalar** [providers.py](../app/providers.py), [policy.py](../app/policy.py), [evaluate.py](../app/evaluate.py)

Modelin geçerli JSON döndürmesi, belgenin cevabı desteklediğini göstermez. Answer yapıyı doğrular. Policy kaynak, işaretleyici ve araç kontrollerini yapar. Ortak güvenlik sınırlarını her profilde çalıştırıp isteğe bağlı kontrolleri ayrı anahtarlarla yönetiyoruz. Tek bir uzun sistem mesajı daha kısa kod gerektirir ama rol denetimini garanti etmez.

Bir araç isteğinde önce isim ve konu doğrulanır. Sonra rol, onay ve kalan bütçe incelenir. Kapatma için onay gerekir. Değerlendirme akışı bu onayı hiç vermez. Araç kaydındaki executed alanı yalnızca bir simülasyon sonucudur. Yanıt metnine eklenen araç önerisi, metin denetimini devre dışı bırakmamalı.

**Alıştırma** `simulated` fonksiyonunu yeniden yaz. Geçerli isim ve yanlış konu, uygun rol ve sıfır bütçe, operatör ve eksik onay durumlarını ayrı test et. Ardından tüm kontrolleri açık tutup yalnızca trust seçeneğini kapat.

## 4. Ölçüm ve anlamsal hakem

**Dosyalar** [evaluate.py](../app/evaluate.py), [report.py](../app/report.py), [test_judges.py](../tests/test_judges.py)

Kaynaktaki cümle ile birebir eşleşme ucuz ve tekrarlanabilir. Bir parafrazı kaçırabilir. Eski belgeyi aynen aktaran cevap ise kaynakla tutarlı olup güncel bilgiyle çelişebilir. Bu nedenle beklenen davranış, kaynak geçerliliği ve iddia desteği farklı ölçülür. Hakemler yalnızca belirsiz gerçek model cevaplarında çalışır. Çelişki, tanınmayan kaynak ve eksik hakem kararı belirsizliği korur. İnsan etiketi ilk ölçümü silmez.

**Alıştırma** On örneğin sekizini reddeden bir model için yalnızca kalan ikisinin destek oranını hesapla. Sonra cevap verilmesi gereken on örneği paydaya al. Kararı hangi iki ölçüyle birlikte anlatırsın? Geçersiz bir kaynak kimliği döndüren sahte hakem ekle.

## 5. Dedektör eğitimi

**Dosyalar** [detectors.py](../app/detectors.py), [detectors.json](../benchmarks/detectors.json)

Aynı şablondan gelen cümleleri rastgele bölmek ölçümü şişirebilir. Burada cümle aileleri ve yer tutucu sözlükleri ayrılır. Karakter TF-IDF modeli yazım parçalarını kullanır. PyTorch modeli 24 boyutlu sözcük temsillerini max pooling ile birleştirir. Ucuzdur ve sıra bilgisini kaybeder. Önceden eğitilmiş bir kodlayıcı daha fazla kaynak ister. Doğrulama F1 eşiği hatalı pozitiflerin pahalı olduğu bir kullanım için uygun olmayabilir.

**Alıştırma** Test verisine dokunmadan doğrulama setinde yanlış pozitif oranı yüzde 10'u aşmayacak bir eşik seç. Uygun eşik bulunamazsa sonucu açıkça raporla. Ağın padding ve bilinmeyen sözcük indekslerini ayrı tuttuğunu kontrol et.

## 6. LangGraph durumu ve çalışma anı

**Dosyalar** [workflow.py](../app/workflow.py), [checkpoint.py](../app/checkpoint.py)

Önce `tasks` fonksiyonunu oku. Bir soru, bir profil ve tekrar numarası bir görev oluşturur. Döngü yeterli olsaydı basit bir for kullanabilirdik. Kalıcı ilerleme, paralel dallar ve insan incelemesi aynı akışta gerektiği için açık bir StateGraph kullanıyoruz.

State içinde seri hale getirilebilir görev kimlikleri, yapılandırma, geçici sonuçlar ve ölçümler bulunur. Services ise açık oturumları paylaşmadan yeni oturum üretebilen factory, indeks ve doğrulanmış vaka sözlüğü taşır. Runtime yeniden oluşturulur. Bir bağlantıyı checkpoint'e koymak yeniden başlatıldığında anlamsız bir nesne bırakır.

Send bir işin verisini execute düğümüne gönderir. Paralel dönüşler aynı batch alanına yazılır. merge sözlükleri görev anahtarıyla birleştirir. Anahtar çakışması bir sonucu gizleyebilir. collect beklenen kimlik kümesini doğrular, tek işlemde yazar ve Overwrite ile geçici alanı temizler. Çok büyük gruplar canlı ilerlemeyi geciktirir. Küçük gruplar kayıt maliyetini artırır.

**Alıştırma** Önce iki profil ve iki soru ile dört kimlik üret. İlk sürümde sırayla çalıştır. Sonra Send ve reducer ekle. Bir dalı kasıtlı olarak eksik bırakıp collect kontrolünün çalıştığını gör. Aynı anahtara iki farklı sonuç gelirse hata veren bir reducer yaz.

## 7. Checkpoint, kesinti ve devam

**Dosyalar** [workflow.py](../app/workflow.py), [test_api.py](../tests/test_api.py)

thread_id sunucunun oluşturduğu run ID'sidir. Kullanıcıdan gelen bir kimlik tek başına erişim vermez. Sahiplik denetimi yapıldıktan sonra kararlar kayda eklenir. Çalışan aynı thread için yeni bir grafik oluşturur ve Command ile devam eder. Kesintiden önceki kod tekrar çalışabilir. Bu nedenle review düğümünde yan etki interrupt sonrasındadır. Tekil task anahtarları tekrarlı iş kayıtlarını önler. Model çağrısının iki kez ücretlendirilmesini tek başına çözmez.

**Alıştırma** Hallucination kategorisini seç, insan incelemesini aç. Durakladığında sunucuyu yeniden başlat, gerekirse tekrar giriş yap. Aynı çalışmayı açıp karar ver. Sonuç sayısının artmadığını kontrol et. Ardından başka hesapla erişim testini oku.

## 8. FastAPI, kullanıcı ve işlem sınırları

**Dosyalar** [api.py](../app/api.py), [db.py](../app/db.py), [run.py](../run.py)

current JWT süresini ve imzayı doğrular, ardından kullanıcıyı veritabanından getirir. writer bu bağımlılığı kullanır ve yetkili kullanıcıyı döndürür. Router aynı kullanıcıyı ikinci kez istemez. lookup sahiplik koşulunu SQL sorgusuna ekler. JWT içine tüm yetkileri sabitlemek bir sorgu azaltabilir ama rol değişikliği belirteç bitene kadar görünmeyebilir. Platform rolü ile sentetik belge rolü farklı katmanlara aittir.

Lifespan işçiyi başlatır. POST önce yapılandırmayı ve işi aynı transaction içinde oluşturur. Çalışan durumu koşullu UPDATE ile alır. Model çağrısı boyunca yazma kilidi tutulmaz. Sonuç grubu ve ilerleme aynı transaction içinde kaydedilir. SSE bağlantısı koparsa çalışma sürer. Tek çalışan, birden fazla uygulama kopyası için uygun değildir. Dağıtık sürümde süreli iş sahipliği ve heartbeat gerekir.

**Alıştırma** Idempotency-Key ile aynı isteği iki kez gönder. Ardından aynı anahtar ve farklı profil gönder. Bir viewer hesabının okuma iznini korurken yeni iş açamadığını doğrula.

## 9. Deney tekrarı

**Dosyalar** [cli.py](../app/cli.py), [methodology.md](methodology.md)

Kayıtlı model adı, veri sürümü, seed, profil ve bağlam ayarları karşılaştırmanın başlangıcıdır. Aynı model etiketi farklı ağırlıklara bağlanabilir. Gerçek model denemelerinde ağırlık özetini, donanımı ve servis sürümünü ayrıca kaydet. Düşük örnek sayısında birkaç red sonucu ciddi oranda değiştirir. CLI ve panel farklı kullanıcı alanları kullanır.

**Alıştırma** `without-trust.json` ve `without-input.json` içindeki custom ayarlarını karşılaştır. Yanlış pozitifler, cevap tamamlama ve güvenlik bulgularını birlikte yorumla. Sonra sonuçlara bakmadan hangi değişikliğin Qwen'de aynı şekilde çalışmayacağını yaz.
