import os
import time
from google import genai
from google.genai import types
from google.genai.errors import APIError
from providers.base import BaseDataProvider
from ai.kullanim import Kullanim
from ai.prompts import SYSTEM_PROMPT_TEMPLATE
from ai.sozluk import sozluk_metni

class BIAgent:
    # Birincil model hafif ve ucuz; yoğun olursa ya da kotası dolarsa yedek devreye girer
    models = ["gemini-3.5-flash-lite", "gemini-3.8-flash"]

    # Bir soruda en çok kaç kez araç çağrılabilir; model hatalı SQL'i sürekli denerse kota boşa harcanmasın
    MAKS_ARAC_TURU = 5

    def __init__(self, data_provider: BaseDataProvider):
        self.client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
        self.data_provider = data_provider
        self.kullanilan_modeller = []  # son chat() çağrısında cevap veren modeller
        self.kullanim = Kullanim()     # son chat() çağrısının token, süre ve maliyeti

    def get_tools(self):
        execute_sql_func = types.FunctionDeclaration(
            name="execute_sql",
            description="Veritabanında DuckDB SQL sorgusu çalıştırır ve sonuçları döner.",
            parameters=types.Schema(
                type="OBJECT",
                properties={
                    "sql_query": types.Schema(
                        type="STRING",
                        description="Tablo adının 'sales' olduğu geçerli SQL sorgusu"
                    )
                },
                required=["sql_query"]
            )
        )

        generate_chart_func = types.FunctionDeclaration(
            name="generate_chart",
            description="Sorgu sonucuna göre ekrana çizilecek grafik konfigürasyonunu oluşturur.",
            parameters=types.Schema(
                type="OBJECT",
                properties={
                    "chart_type": types.Schema(type="STRING", enum=["bar", "line", "pie"]),
                    "title": types.Schema(type="STRING"),
                    "x_column": types.Schema(type="STRING"),
                    "y_column": types.Schema(type="STRING")
                },
                required=["chart_type", "title", "x_column", "y_column"]
            )
        )
        return [types.Tool(function_declarations=[execute_sql_func, generate_chart_func])]


    def _generate_with_fallback(self, contents, config):
        last_error = None
        for model_name in self.models:
            try:
                basla = time.perf_counter()
                yanit = self.client.models.generate_content(
                    model=model_name,
                    contents=contents,
                    config=config
                )
                self.kullanim += Kullanim.yanittan(model_name, yanit, time.perf_counter() - basla)
                if model_name not in self.kullanilan_modeller:
                    self.kullanilan_modeller.append(model_name)
                return yanit
            except APIError as e:
                last_error = e
                error_msg = str(e)
                # 503 (Yoğunluk), 429 (Kota) veya 404 durumunda beklemeden yedek modele geç
                if any(code in error_msg for code in ["503", "429", "404", "UNAVAILABLE", "RESOURCE_EXHAUSTED", "NOT_FOUND"]):
                    time.sleep(0.5)
                    continue
                raise e
        raise last_error

    def chat(self, user_message: str, history: list):
        self.kullanilan_modeller = []
        self.kullanim = Kullanim()
        system_prompt = SYSTEM_PROMPT_TEMPLATE.format(
            db_schema=self.data_provider.get_schema(), sozluk=sozluk_metni()
        )
        
        config = types.GenerateContentConfig(
            system_instruction=system_prompt,
            tools=self.get_tools(),
            temperature=0.1
        )

        contents = []
        for msg in history:
            role = "model" if msg["role"] == "assistant" else "user"
            text_content = str(msg.get("content") or " ")
            contents.append(types.Content(role=role, parts=[types.Part.from_text(text=text_content)]))
        
        contents.append(types.Content(role="user", parts=[types.Part.from_text(text=user_message)]))

        response = self._generate_with_fallback(contents, config)

        last_df = None
        chart_config = None
        executed_sql = None
        tur = 0

        while response.function_calls:
            if tur == self.MAKS_ARAC_TURU:
                # Yarım kalan sorgunun tablosu cevap gibi gösterilmez; son SQL inceleme için döner
                return ("Bu soruyu sınırlı sayıda denemede cevaplayamadım. "
                        "Soruyu daha dar veya daha açık yazıp tekrar deneyin."), None, None, executed_sql
            tur += 1
            contents.append(response.candidates[0].content)
            
            tool_response_parts = []
            for call in response.function_calls:
                tool_name = call.name
                tool_inputs = call.args or {}
                tool_result_content = ""

                if tool_name == "execute_sql":
                    try:
                        sql = tool_inputs.get("sql_query", "")
                        executed_sql = sql
                        df = self.data_provider.run_query(sql)
                        last_df = df
                        # LLM'e aşırı büyük JSON gitmesini önlemek için ilk 50 satırı özet olarak ver
                        tool_result_content = df.head(50).to_json(orient="records")
                    except Exception as e:
                        tool_result_content = f"Hata: {str(e)}"

                elif tool_name == "generate_chart":
                    chart_config = dict(tool_inputs)
                    tool_result_content = "Grafik konfigürasyonu kaydedildi."

                tool_response_parts.append(
                    types.Part.from_function_response(
                        name=tool_name,
                        response={"result": tool_result_content}
                    )
                )

            contents.append(types.Content(
                role="user",
                parts=tool_response_parts
            ))

            response = self._generate_with_fallback(contents, config)

        final_text = response.text or ""

        if not final_text.strip():
            if chart_config:
                final_text = "İstediğiniz grafik ve analitik özet oluşturuldu."
            elif last_df is not None:
                final_text = "Veri sorgulandı ve sonuçlar hazırlandı."
            else:
                final_text = "İşleminiz tamamlandı."

        return final_text, last_df, chart_config, executed_sql