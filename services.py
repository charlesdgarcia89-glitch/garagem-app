import os
import uuid
import base64
import requests
import time
from openai import OpenAI
from flask import current_app

# Inicializa o cliente da OpenAI
def get_openai_client():
    # Tenta a configuração pela app config, depois pelo ambiente
    api_key = None
    try:
        api_key = current_app.config.get('OPENAI_API_KEY')
    except RuntimeError:
        # Sem app context, tente variáveis de ambiente
        api_key = None
    if not api_key:
        api_key = os.environ.get('OPENAI_API_KEY')

    if not api_key or api_key.strip() == '' or api_key.lower().startswith('sua_chave'):
        raise ValueError(
            "OPENAI_API_KEY não configurada. Defina a variável de ambiente OPENAI_API_KEY ou atualize o arquivo .env com sua chave." 
        )

    return OpenAI(api_key=api_key)

class ImageService:
    @staticmethod
    def process_image(image_path, background_type, plan_tier):
        """
        Edita a imagem usando a API Miragic Image-to-Image.
        
        Parâmetros:
        - image_path: nome do arquivo (dentro de UPLOAD_FOLDER)
        - background_type: 'blur', 'black', 'showroom', 'garage'
        - plan_tier: (não usado, mantido para compatibilidade)
        
        Retorna o nome do arquivo salvo na pasta de uploads (string).
        Em caso de erro, retorna o nome original recebido.
        """
        upload_dir = current_app.config.get('UPLOAD_FOLDER')
        if not upload_dir:
            return image_path
        
        src_path = os.path.join(upload_dir, image_path)
        if not os.path.exists(src_path):
            print(f"ImageService: arquivo não encontrado: {src_path}")
            return image_path
        
        # Ler chave API e URL
        try:
            api_key = current_app.config.get('MIRAGIC_API_KEY') or os.environ.get('MIRAGIC_API_KEY')
            base_url = current_app.config.get('MIRAGIC_BASE_URL') or os.environ.get('MIRAGIC_BASE_URL', 'https://backend.miragic.ai')
        except RuntimeError:
            api_key = os.environ.get('MIRAGIC_API_KEY')
            base_url = os.environ.get('MIRAGIC_BASE_URL', 'https://backend.miragic.ai')
        
        if not api_key:
            print('ImageService: MIRAGIC_API_KEY não configurada — retornando imagem original')
            return image_path
        
        # Mapear tipo de background para um prompt Image-to-Image
        prompt_map = {
            'blur': 'Keep the car, blur the background slightly. Enhance brightness and contrast. Professional photo quality.',
            'black': 'Keep the car, remove background and replace with solid black. Enhance brightness and contrast. Professional photo quality.',
            'showroom': 'Keep the car, replace background with a modern showroom interior. Enhance brightness and contrast. Professional photo quality.',
            'garage': 'Keep the car, replace background with a professional garage setting. Enhance brightness and contrast. Professional photo quality.'
        }
        prompt = prompt_map.get(background_type, prompt_map['blur'])
        
        # Endpoint da API Miragic Image-to-Image
        endpoint = f"{base_url}/api/v1/image/image-to-image"
        
        headers = {
            'X-API-Key': api_key
        }
        
        # Preparar arquivo para upload
        try:
            files_handle = open(src_path, 'rb')
        except Exception as e:
            print(f"ImageService: erro ao abrir arquivo {src_path}: {e}")
            return image_path
        
        files = {
            'image': files_handle
        }
        
        data = {
            'prompt': prompt,
            'model': 'flux',
        }
        
        # Tentar criar a tarefa de geração
        try:
            resp = requests.post(endpoint, headers=headers, files=files, data=data, timeout=60)
        except Exception as e:
            print(f"ImageService: erro na chamada Miragic: {e}")
            try:
                files_handle.close()
            except Exception:
                pass
            return image_path
        
        # Fechar arquivo
        try:
            files_handle.close()
        except Exception:
            pass
        
        if resp.status_code != 200:
            print(f"ImageService: Miragic retornou status {resp.status_code}: {resp.text}")
            return image_path
        
        # Parsear resposta e extrair jobId
        try:
            job_data = resp.json()
            if not job_data.get('success'):
                print(f"ImageService: Miragic retornou success=false: {job_data.get('message')}")
                return image_path
            
            job_id = job_data.get('data', {}).get('jobId')
            if not job_id:
                print(f"ImageService: jobId não encontrado na resposta: {job_data}")
                return image_path
        except Exception as e:
            print(f"ImageService: erro ao parsear resposta Miragic: {e}")
            return image_path
        
        # Polling para aguardar conclusão
        max_attempts = 120  # ~2 minutos com 1s entre tentativas
        for attempt in range(max_attempts):
            time.sleep(1)
            
            try:
                status_resp = requests.get(
                    f"{base_url}/api/v1/image/jobs/{job_id}",
                    headers=headers,
                    timeout=10
                )
            except Exception as e:
                print(f"ImageService: erro ao checar status job {job_id}: {e}")
                continue
            
            if status_resp.status_code != 200:
                print(f"ImageService: erro ao checar status job {job_id}: {status_resp.status_code}")
                continue
            
            try:
                status_data = status_resp.json()
                status = status_data.get('data', {}).get('status')
            except Exception as e:
                print(f"ImageService: erro ao parsear status resposta: {e}")
                continue
            
            if status == 'COMPLETED':
                image_url = status_data.get('data', {}).get('imageUrl')
                if not image_url:
                    print("ImageService: imageUrl não encontrado em resposta COMPLETED")
                    return image_path
                
                # Baixar a imagem processada
                try:
                    img_resp = requests.get(image_url, timeout=30)
                    if img_resp.status_code != 200:
                        print(f"ImageService: erro ao baixar imagem {image_url}: {img_resp.status_code}")
                        return image_path
                    
                    new_filename = f"edited_{uuid.uuid4().hex}_{os.path.basename(image_path)}"
                    dest_path = os.path.join(upload_dir, new_filename)
                    
                    with open(dest_path, 'wb') as f:
                        f.write(img_resp.content)
                    
                    print(f"ImageService: imagem editada salva em {new_filename}")
                    return new_filename
                except Exception as e:
                    print(f"ImageService: erro ao salvar imagem processada: {e}")
                    return image_path
            
            elif status == 'FAILED':
                error_msg = status_data.get('data', {}).get('error', 'erro desconhecido')
                print(f"ImageService: job {job_id} falhou: {error_msg}")
                return image_path
            
            elif status == 'PENDING':
                progress = status_data.get('data', {}).get('progress', 0)
                print(f"ImageService: aguardando conclusão... progress={progress}% (tentativa {attempt+1}/{max_attempts})")
            
            else:
                print(f"ImageService: status desconhecido: {status}")
        
        print(f"ImageService: timeout aguardando processamento do job {job_id}")
        return image_path

class TextService:
    @staticmethod
    def generate_caption(car_model, year, km, price, extra_notes, whatsapp):
        """
        Gera uma legenda persuasiva para venda de carro usando OpenAI.
        """
        def fallback_caption():
            caption = f"{car_model} {year}, {km} km rodados"
            if price:
                caption += f", por apenas {price}!"
            if extra_notes:
                caption += f" {extra_notes}"
            caption += " Entre em contato para mais informações!"
            return caption

        try:
            client = get_openai_client()
            prompt = f"""
Você é um especialista em marketing automotivo e copywriter com foco em vendas online. Crie uma legenda envolvente para o Instagram com o objetivo de vender o carro descrito abaixo. Use técnicas de copywriting como escassez, urgência, exclusividade, prova social e benefícios emocionais. Escreva como se estivesse falando diretamente com o cliente ideal.

Detalhes do carro:
- Modelo: {car_model}
- Ano: {year}
- Quilometragem: {km} km
- Preço: {price if price else 'sob consulta'}
- Informações adicionais: {extra_notes if extra_notes else 'Nenhuma'}
- WhatsApp para contato: {whatsapp if whatsapp else 'Não informado'}

Objetivo:
- Nos primeiro 150 caracteres, destaque os principais atrativos do carro. Nos caracteres restantes, reforce a urgência e chame para ação.
- No maximo 300 caracteres.
- Atrair compradores reais nas redes sociais
- Usar linguagem persuasiva e natural
- Incluir emojis estrategicamente
- Terminar com uma chamada para ação (ex: "Chame no direct", "Agende sua visita", "Fale no WhatsApp")
- NÃO inclua hashtags na legenda; as hashtags serão geradas separadamente.

Destaque os diferenciais do carro e evite frases genéricas.
"""
            response = client.chat.completions.create(
                model="gpt-3.5-turbo",
                messages=[
                    {"role": "system", "content": "Você é um especialista em marketing automotivo."},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.8,
                max_tokens=250
            )
            # Compatibilidade com diferentes formatos de resposta
            def _extract_content(resp):
                try:
                    return resp.choices[0].message.content
                except Exception:
                    try:
                        return resp.choices[0].message["content"]
                    except Exception:
                        try:
                            return resp.choices[0].text
                        except Exception:
                            return None

            content = _extract_content(response)
            if content:
                return content.strip()
            else:
                raise ValueError('Resposta da API sem conteúdo esperado')
        except Exception as e:
            print(f"Erro ao gerar legenda com OpenAI: {e}")
            return fallback_caption()

    @staticmethod
    def generate_hashtags(caption, car_model):
        """
        Gera hashtags com base na legenda e no modelo do carro usando OpenAI.
        """
        try:
            client = get_openai_client()
            prompt = f"""
Você é um especialista em SEO e marketing automotivo para redes sociais. Com base na legenda abaixo e no modelo do carro, gere uma lista de hashtags em português para Instagram que aumentem o alcance da publicação e atraiam compradores reais.

Legenda:
\"\"\"{caption}\"\"\"

Modelo do carro: {car_model}

Requisitos:
- Use hashtags populares e específicas do nicho automotivo
- Misture termos amplos com palavras-chave do modelo
- Evite repetições
- Liste no máximo 5 hashtags, uma por linha
"""
            response = client.chat.completions.create(
                model="gpt-3.5-turbo",
                messages=[
                    {"role": "system", "content": "Você é um especialista em SEO e marketing automotivo para redes sociais."},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.8,
                max_tokens=150
            )
            def _extract_content(resp):
                try:
                    return resp.choices[0].message.content
                except Exception:
                    try:
                        return resp.choices[0].message["content"]
                    except Exception:
                        try:
                            return resp.choices[0].text
                        except Exception:
                            return None

            content = _extract_content(response)
            if content:
                # Extrai apenas tokens que começam com '#'
                import re
                tags = re.findall(r"#[\wÀ-ú-]+", content)
                if tags:
                    # Normaliza: remove duplicatas mantendo ordem
                    seen = set()
                    unique = []
                    for t in tags:
                        if t.lower() not in seen:
                            seen.add(t.lower())
                            unique.append(t)
                    return " ".join(unique)
                # fallback: retorna a resposta limpa em uma linha
                return ' '.join(line.strip() for line in content.splitlines() if line.strip())
            else:
                raise ValueError('Resposta da API sem conteúdo esperado')
        except Exception as e:
            print(f"Erro ao gerar hashtags com OpenAI: {e}")
            return "#carros #vendadecarros #automoveis #carrosbrasil #ofertadecarro"
